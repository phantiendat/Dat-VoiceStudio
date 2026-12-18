"""DAT-AI loopback contracts. No model imports, downloads, proxy or redirects."""
from __future__ import annotations

import base64
import http.client
import json
import math
import os
import re
import time
from urllib.parse import urlencode

V_RATE = 48000
W_RATE = 16000


def enabled():
    return os.environ.get("DAT_SHARED_AI") == "1"


def port_for(service):
    key, default = {"dat-vieneu": ("DAT_VIENEU_PORT", 18766),
                    "dat-whisperx": ("DAT_WHISPERX_PORT", 18767)}[service]
    value = int(os.environ.get(key, default))
    if not 1024 <= value <= 65535:
        raise ValueError(f"Invalid {key}")
    return value


def request(service, path, *, body=None, content_type=None, timeout=120, limit=2_000_000):
    """Read a bounded response, fail closed on malformed/partial output."""
    conn = http.client.HTTPConnection("127.0.0.1", port_for(service), timeout=timeout)
    try:
        headers = {"Content-Type": content_type} if body is not None else {}
        conn.request("POST" if body is not None else "GET", path, body, headers)
        with conn.getresponse() as response:
            status = response.status
            if status != 200:
                raise ServiceError(service, status)
            payload = response.read(limit + 1)
            if len(payload) > limit:
                raise ValueError(f"{service} response exceeds limit")
            return payload, response.headers
    finally:
        conn.close()


class ServiceError(RuntimeError):
    def __init__(self, service, status):
        self.status = status
        super().__init__(f"{service} returned HTTP {status}; check the shared service.")


def health(service, *, cloning=False):
    raw, _ = request(service, "/health", timeout=2, limit=8192)
    data = json.loads(raw)
    rate, model = (V_RATE, "v3turbo") if service == "dat-vieneu" else (W_RATE, "large-v3-turbo")
    if (data.get("service") != service or data.get("ready") is not True
            or data.get("sample_rate") != rate or data.get("model") != model):
        raise ValueError(f"{service} is not ready or has an incompatible model")
    if cloning and "clone_wav" not in data.get("capabilities", []):
        raise ValueError("Update the existing shared VieNeu service to enable cloning")
    return data


def availability(service, *, cloning=False):
    try:
        health(service, cloning=cloning)
        return True, "ready"
    except (OSError, http.client.HTTPException, ValueError, RuntimeError):
        return False, f"Configure/start {service} on loopback (see DAT-AI setup guide)."


def chunks(text, size=360):
    """Bound batch monopolization; split on whitespace or hard limit as needed."""
    remaining = text.strip()
    while remaining:
        if len(remaining) <= size:
            yield remaining
            return
        cut = max(remaining.rfind(c, 0, size + 1) for c in (" ", "\n", ". ", "! ", "? "))
        if cut < size // 2:
            cut = size
        yield remaining[:cut].strip()
        remaining = remaining[cut:].strip()


def speech(text, voice=None, reference=None):
    if not text.strip():
        raise ValueError("Speech text must not be empty")
    parts = []
    for chunk in chunks(text):
        payload = {"model": "v3turbo", "input": chunk, "response_format": "pcm",
                   "speed": 1, "priority": "batch"}
        path = "/v1/audio/speech"
        if reference is not None:
            payload["reference_wav_base64"] = base64.b64encode(reference).decode("ascii")
            path = "/v1/audio/clone"
        else:
            payload["voice"] = voice
        data, headers = request("dat-vieneu", path,
                                body=json.dumps(payload, ensure_ascii=False).encode(),
                                content_type="application/json", timeout=300,
                                limit=V_RATE * 2 * 180)
        if (headers.get("X-Audio-Format") != "pcm_s16le_mono"
                or headers.get("X-Sample-Rate") != str(V_RATE) or not data or len(data) % 2):
            raise ValueError("Invalid VieNeu PCM stream")
        parts.append(data)
    return b"".join(parts)


def transcribe_pcm(pcm, language, *, timeout=300):
    """Sequential <=25s chunks; retry only busy responses and offset timestamps."""
    language = (language or os.environ.get("DAT_WHISPERX_LANGUAGE", "en")).lower()
    if language == "auto":
        language = os.environ.get("DAT_WHISPERX_LANGUAGE", "en").lower()
    if not re.fullmatch("[a-z]{2}", language):
        raise ValueError("Choose an explicit two-letter WhisperX source language")
    if len(pcm) % 2:
        raise ValueError("ASR requires whole PCM16 samples")
    size = W_RATE * 2 * 25
    deadline = time.monotonic() + timeout
    rows = []
    for offset in range(0, len(pcm), size):
        fragment = pcm[offset:offset + size]
        duration = len(fragment) / (2 * W_RATE)
        if duration < 0.1:
            fragment += b"\0" * (int(W_RATE * 0.1) * 2 - len(fragment))
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Shared WhisperX deadline expired")
            try:
                raw, _ = request("dat-whisperx", "/v1/transcribe?" + urlencode({"language": language}),
                                 body=fragment, content_type="application/octet-stream",
                                 timeout=remaining)
                break
            except ServiceError as exc:
                if exc.status != 503:
                    raise
                time.sleep(min(0.35, max(0, deadline - time.monotonic())))
        result = json.loads(raw)
        for segment in result["segments"]:
            start, end = float(segment["start"]), float(segment["end"])
            if not math.isfinite(start) or not math.isfinite(end) or end < start:
                raise ValueError("Invalid shared WhisperX timestamps")
            start, end = max(0, start), min(duration, end)
            text = segment["text"].strip()
            if text and end > start:
                shift = offset / (W_RATE * 2)
                rows.append({"start": start + shift, "end": end + shift,
                             "text": text, "words": []})
    return {"segments": rows, "chunks": [{"text": s["text"], "timestamp": (s["start"], s["end"])}
                                        for s in rows], "language": language}
