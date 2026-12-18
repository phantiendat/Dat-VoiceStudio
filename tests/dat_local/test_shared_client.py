"""Offline contract tests, independent of model installations."""
import json
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from services import dat_shared_client as client


class SharedClientTests(unittest.TestCase):
    def test_health_model_and_clone_capability(self):
        good = {"service": "dat-vieneu", "model": "v3turbo",
                "ready": True, "sample_rate": 48000}
        with patch.object(client, "request", return_value=(json.dumps(good).encode(), {})):
            self.assertTrue(client.health("dat-vieneu")["ready"])
            with self.assertRaisesRegex(ValueError, "cloning"):
                client.health("dat-vieneu", cloning=True)
        good["model"] = "wrong"
        with patch.object(client, "request", return_value=(json.dumps(good).encode(), {})):
            with self.assertRaises(ValueError):
                client.health("dat-vieneu")

    def test_speech_chunks_and_batch_priority(self):
        headers = {"X-Sample-Rate": "48000", "X-Audio-Format": "pcm_s16le_mono"}
        with patch.object(client, "request", return_value=(b"\0\0", headers)) as req:
            audio = client.speech("Xin chào anh Đạt. " * 50, "Thiện Minh")
            self.assertGreater(req.call_count, 1)
            self.assertEqual(len(audio), req.call_count * 2)
            for call in req.call_args_list:
                self.assertEqual(call.args, ("dat-vieneu", "/v1/audio/speech"))
                body = json.loads(call.kwargs["body"])
                self.assertLessEqual(len(body["input"]), 360)
                self.assertEqual(body["priority"], "batch")
                self.assertEqual(body["voice"], "Thiện Minh")
    def test_clone_contract(self):
        with patch.object(client, "request", return_value=(b"ab", {"X-Sample-Rate": "48000",
                      "X-Audio-Format": "pcm_s16le_mono"})) as req:
            self.assertEqual(client.speech("Xin chào", reference=b"wave"), b"ab")
            self.assertEqual(req.call_args.args[1], "/v1/audio/clone")
            self.assertEqual(json.loads(req.call_args.kwargs["body"])["reference_wav_base64"], "d2F2ZQ==")

    def test_malformed_audio_rejected(self):
        headers = {"X-Sample-Rate": "48000", "X-Audio-Format": "pcm_s16le_mono"}
        with patch.object(client, "request", return_value=(b"a", headers)):
            with self.assertRaises(ValueError):
                client.speech("Hello", "voice")

    def test_asr_chunks_and_offsets(self):
        result = {"segments": [{"text": " hi ", "start": 0.1, "end": 0.9}]}
        with patch.object(client, "request", return_value=(json.dumps(result).encode(), {})) as req:
            out = client.transcribe_pcm(b"\0\0" * 16000 * 26, "en")
            self.assertEqual(req.call_count, 2)
            self.assertEqual(len(req.call_args_list[0].kwargs["body"]), 800000)
            self.assertEqual(out["segments"][1]["start"], 25.1)
            self.assertEqual(out["segments"][1]["words"], [])

    def test_asr_retries_only_busy(self):
        with patch.object(client, "request", side_effect=[
                client.ServiceError("dat-whisperx", 503), (b'{"segments":[]}', {})]) as req, patch.object(client.time, "sleep"):
            client.transcribe_pcm(b"\0\0" * 1600, "vi")
            self.assertEqual(req.call_count, 2)
        with patch.object(client, "request", side_effect=client.ServiceError("dat-whisperx", 400)) as req:
            with self.assertRaises(client.ServiceError):
                client.transcribe_pcm(b"\0\0" * 1600, "en")
            self.assertEqual(req.call_count, 1)

if __name__ == "__main__":
    unittest.main()
