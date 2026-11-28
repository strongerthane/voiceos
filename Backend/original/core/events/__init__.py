"""VoiceOS event types.

Typed events published on the event bus. Each event is a simple dataclass
with a ``type`` string and a ``payload`` dict.
"""

from .events import (
    MIC_AUDIO,
    SPEECH_TRANSCRIBED,
    SPEECH_ERROR,
    INTENT_PARSED,
    ACTION_EXECUTED,
    ACTION_ERROR,
    SCREEN_CONTEXT_CAPTURED,
    HIGHLIGHT_STARTED,
    HIGHLIGHT_STOPPED,
    TTS_SPEAK,
    TTS_DONE,
    INTERRUPT,
    Event,
)

__all__ = [
    "MIC_AUDIO",
    "SPEECH_TRANSCRIBED",
    "SPEECH_ERROR",
    "INTENT_PARSED",
    "ACTION_EXECUTED",
    "ACTION_ERROR",
    "SCREEN_CONTEXT_CAPTURED",
    "HIGHLIGHT_STARTED",
    "HIGHLIGHT_STOPPED",
    "TTS_SPEAK",
    "TTS_DONE",
    "INTERRUPT",
    "Event",
]
