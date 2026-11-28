"""Typed event constants and the base Event dataclass."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict


# Voice / STT events
MIC_AUDIO = "mic.audio"
SPEECH_TRANSCRIBED = "speech.transcribed"
SPEECH_ERROR = "speech.error"

# Intent / action events
INTENT_PARSED = "intent.parsed"
ACTION_EXECUTED = "action.executed"
ACTION_ERROR = "action.error"

# Screen context / highlight events
SCREEN_CONTEXT_CAPTURED = "screen.context.captured"
HIGHLIGHT_STARTED = "screen.highlight.started"
HIGHLIGHT_STOPPED = "screen.highlight.stopped"

# TTS events
TTS_SPEAK = "tts.speak"
TTS_DONE = "tts.done"

# Control events
INTERRUPT = "interrupt"


@dataclass
class Event:
    """A typed event on the VoiceOS event bus.

    ``type`` is a string constant (one of the MIC_AUDIO / SPEECH_* / etc.
    values above). ``payload`` carries arbitrary event-specific data.
    """

    type: str
    payload: Dict[str, Any] = field(default_factory=dict)
