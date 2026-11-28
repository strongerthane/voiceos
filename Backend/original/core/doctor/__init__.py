"""VoiceOS doctor — health check system.

Run `python -m core.doctor` to probe every subsystem: microphone, STT
providers, TTS engine, AI backends, config, and hotkey registration.
"""

from .doctor import Doctor, run_checks

__all__ = [
    "Doctor",
    "run_checks",
]
