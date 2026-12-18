"""VoiceStudio ASR adapter: external WhisperX, segment timing, not word alignment."""
from services import dat_shared_client as client
from services.asr_backend import ASRBackend, _decode_audio_16k_mono


class DatWhisperXBackend(ASRBackend):
    id = "dat-whisperx"
    display_name = "DAT WhisperX large-v3-turbo (shared)"

    @classmethod
    def is_available(cls):
        return client.availability("dat-whisperx")

    def ensure_loaded(self):
        client.health("dat-whisperx")

    def transcribe(self, audio_path, *, word_timestamps=True, language=None,
                   initial_prompt=None, temperature=None, task="transcribe"):
        import numpy as np
        if task != "transcribe":
            raise ValueError("Shared WhisperX transcribes only; translate with oMLX")
        self.ensure_loaded()
        audio = _decode_audio_16k_mono(audio_path)
        pcm = np.clip(audio * 32768, -32768, 32767).astype("<i2").tobytes()
        # Real segment timestamps only. Never invent word timestamps or speaker IDs.
        return client.transcribe_pcm(pcm, language, timeout=max(300, len(pcm) / 32000 * 4))
