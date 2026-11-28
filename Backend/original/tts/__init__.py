"""Text-to-speech engine registry for VoiceOS.

Pluggable TTS backends: Windows System.Speech (SAPI, zero install) as the
default, with optional Kokoro/Coqui engines when available.
"""

from __future__ import annotations

from .engine_factory import TTSEngine, create_engine, get_default_engine
from .registry import TTSRegistry, register_engine, get_registry

__all__ = [
    "TTSEngine",
    "create_engine",
    "get_default_engine",
    "TTSRegistry",
    "register_engine",
    "get_registry",
]
