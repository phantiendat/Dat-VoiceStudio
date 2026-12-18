"""VoiceStudio TTS adapter: one external VieNeu model, including dubbing references."""
from __future__ import annotations

import io
import math
import subprocess
import wave

from services import dat_shared_client as client
from services.tts_backend import TTSBackend


def _ffmpeg(args, *, source=None):
    from services.ffmpeg_utils import find_ffmpeg, local_inputs_only
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg is required for VieNeu reference audio and speed adjustment")
    cmd = local_inputs_only([ffmpeg, "-nostdin", "-v", "error", *args], tool="ffmpeg")
    return subprocess.run(cmd, input=source, capture_output=True, check=True, timeout=60).stdout


def reference_wav(path):
    # Normalize the first eight seconds to bounded, standard WAV. Do not expose file paths to the server.
    pcm = _ffmpeg(["-i", str(path), "-t", "8", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"])
    if not 9600 <= len(pcm) <= 768000 or len(pcm) % 2:
        raise ValueError("VieNeu needs a readable reference between 0.1 and 8 seconds")
    f = io.BytesIO()
    with wave.open(f, "wb") as out:
        out.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        out.writeframes(pcm)
    return f.getvalue()


def adjust_speed(pcm, speed):
    if not math.isfinite(speed) or not 0.25 <= speed <= 4:
        raise ValueError("VieNeu speed must be between 0.25 and 4")
    if abs(speed - 1) < 1e-6:
        return pcm
    # FFmpeg atempo preserves pitch; chain factors within [0.5, 2].
    factors = []
    while speed > 2:
        factors.append(2.0)
        speed /= 2
    while speed < 0.5:
        factors.append(0.5)
        speed /= 0.5
    factors.append(speed)
    filters = ",".join(f"atempo={factor:.8g}" for factor in factors)
    out = _ffmpeg(["-f", "s16le", "-ar", "48000", "-ac", "1", "-i", "pipe:0",
                   "-af", filters, "-f", "s16le", "pipe:1"], source=pcm)
    if not out or len(out) % 2:
        raise ValueError("FFmpeg produced invalid PCM")
    return out


class DatVieNeuBackend(TTSBackend):
    id = "dat-vieneu"
    display_name = "DAT VieNeu v3 Turbo (shared)"
    supports_cloning = True
    supports_voice_design = False
    supports_num_step = False
    supports_guidance_scale = False
    applies_own_mastering = True
    max_ref_seconds = 8
    ref_strategy = "head"
    catalogue_language_codes = ("vi", "en")
    # Published v3 Turbo preset roster. The installed SDK is authoritative.
    PRESET_VOICES = ("Minh Quân", "Anh Khôi", "Đoan Trang", "Mai Anh", "Ngọc Trân",
                     "Quang Sơn", "Minh Đức", "Adam", "Mạnh Dũng", "Kim Thanh",
                     "Ngọc Huyền", "Minh Triết", "Ngọc Linh", "Mỹ Duyên", "Phạm Tuyên",
                     "Thái Sơn", "Quỳnh Anh", "Thùy Dung", "Thanh Bình", "Thục Đoan",
                     "Trúc Ly", "Đức Trí", "Xuân Vĩnh")
    DEFAULT_VOICE = "Minh Quân"

    @property
    def sample_rate(self):
        return client.V_RATE

    @property
    def supported_languages(self):
        return list(self.catalogue_language_codes)

    @classmethod
    def is_available(cls):
        return client.availability("dat-vieneu", cloning=True)

    def ensure_ready(self):
        client.health("dat-vieneu", cloning=True)

    def generate(self, text, **kw):
        import numpy as np
        import torch
        self._check_language(kw.get("language"))
        self.ensure_ready()
        ref = kw.get("ref_audio")
        if kw.get("instruct") and not ref:
            raise ValueError("VieNeu does not support Voice Design. Choose a preset or reference.")
        voice = kw.get("voice") or self.DEFAULT_VOICE
        if voice not in self.PRESET_VOICES and not ref:
            raise ValueError("Unknown VieNeu preset")
        data = client.speech(text, voice=voice, reference=reference_wav(ref) if ref else None)
        data = adjust_speed(data, float(kw.get("speed", 1.0) or 1.0))
        return torch.from_numpy(np.frombuffer(data, dtype="<i2").astype(np.float32)
                                / 32768.0).unsqueeze(0)

    def unload(self):
        # The other applications still use the model. Never stop their process.
        pass
