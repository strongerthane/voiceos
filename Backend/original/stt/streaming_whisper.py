"""Streaming faster-whisper STT provider with VAD gating.

Uses faster-whisper (CTranslate2) for offline transcription. Falls back to
Google Speech Recognition if faster-whisper is unavailable (e.g. its `av`
DLL is blocked by Windows App Control on Python 3.14).
"""

from __future__ import annotations

import io
import wave
from typing import Optional

from stt.registry import STTProvider, get_registry


class StreamingWhisperProvider:
    """faster-whisper based STT provider."""

    def __init__(self, model_size: str = "base",
                 device: str = "cpu", compute_type: str = "int8",
                 vad_filter: bool = True) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.vad_filter = vad_filter
        self._model = None
        self._load_error: Optional[Exception] = None

    def _load(self):
        if self._model is not None:
            return
        if self._load_error is not None:
            return
        try:
            from faster_whisper import WhisperModel
            self._model = WhisperModel(
                self.model_size, device=self.device,
                compute_type=self.compute_type,
            )
        except Exception as exc:  # noqa: BLE001
            self._load_error = exc
            print(f"[STT] faster-whisper unavailable: {exc}", flush=True)

    def is_available(self) -> bool:
        self._load()
        return self._model is not None

    def transcribe(self, audio_bytes: bytes, sample_rate: int) -> str:
        self._load()
        if self._model is None:
            raise RuntimeError("faster-whisper model failed to load")
        # Convert raw PCM to a WAV in memory for faster-whisper.
        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(sample_rate)
            wf.writeframes(audio_bytes)
        wav_buf.seek(0)
        segments, _info = self._model.transcribe(
            wav_buf, vad_filter=self.vad_filter,
        )
        text = " ".join(seg.text for seg in segments).strip()
        return text


def _register_default_providers() -> None:
    """Register built-in STT providers with the global registry."""
    from stt.registry import get_registry
    reg = get_registry()

    # Google Speech Recognition provider (existing path via voice_io).
    class GoogleSTTProvider:
        name = "google"

        def is_available(self) -> bool:
            try:
                import speech_recognition  # noqa: F401
                return True
            except ImportError:
                return False

        def transcribe(self, audio_bytes: bytes, sample_rate: int) -> str:
            import speech_recognition as sr
            import numpy as np
            arr = np.frombuffer(audio_bytes, dtype="<i2").astype(np.float32)
            audio = sr.AudioData(audio_bytes, sample_rate, 2)
            recognizer = sr.Recognizer()
            return recognizer.recognize_google(audio)

    # Gemini fallback provider (existing path via voice_io).
    class GeminiSTTProvider:
        name = "gemini"

        def is_available(self) -> bool:
            import os
            return bool(os.environ.get("GEMINI_API_KEY")
                        or os.environ.get("GOOGLE_API_KEY"))

        def transcribe(self, audio_bytes: bytes, sample_rate: int) -> str:
            import os
            import tempfile
            import wave as _wave
            import google.generativeai as genai

            api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            genai.configure(api_key=api_key)
            tmp_path = None
            try:
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp_path = tmp.name
                with _wave.open(tmp_path, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sample_rate)
                    wf.writeframes(audio_bytes)
                uploaded = genai.upload_file(tmp_path)
                model = genai.GenerativeModel("gemini-1.5-flash")
                response = model.generate_content([
                    "Transcribe this audio file exactly as spoken. Return only "
                    "the transcribed text, no additional commentary.",
                    uploaded,
                ])
                return response.text.strip()
            finally:
                if tmp_path:
                    try:
                        import os as _os
                        if _os.path.exists(tmp_path):
                            _os.unlink(tmp_path)
                    except OSError:
                        pass

    reg.register(GoogleSTTProvider(), preferred=True, default=True)
    reg.register(GeminiSTTProvider(), preferred=True)

    whisper = StreamingWhisperProvider()
    if whisper.is_available():
        reg.register(whisper, preferred=True)


_register_default_providers()

__all__ = [
    "StreamingWhisperProvider",
    "get_registry",
]
