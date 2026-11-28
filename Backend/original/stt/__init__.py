"""Speech-to-text provider registry and streaming pipeline for VoiceOS.

Pluggable STT backends: Google Speech Recognition (via speech_recognition),
Gemini fallback, and faster-whisper streaming (when the av/DLL dependency
is available on the platform).
"""

from __future__ import annotations

from .registry import STTRegistry, STTProvider, register_provider, get_registry

__all__ = [
    "STTRegistry",
    "STTProvider",
    "register_provider",
    "get_registry",
]
