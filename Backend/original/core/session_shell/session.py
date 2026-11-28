"""Session shell: wake word detection and session persistence.

Wakes VoiceOS on a spoken wake word (e.g. "hey voiceos") and persists
session state across turns.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional, Dict, Any

from core.event_bus import EventBus, get_event_bus
from core.events.events import SPEECH_TRANSCRIBED


@dataclass
class SessionState:
    """Persistent session state."""

    session_id: str
    created_at: float = field(default_factory=time.time)
    last_active_at: float = field(default_factory=time.time)
    turn_count: int = 0
    wake_word: Optional[str] = None
    context: Dict[str, Any] = field(default_factory=dict)
    history: list = field(default_factory=list)

    def save(self, path: str) -> None:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)

    @staticmethod
    def load(path: str) -> "SessionState":
        if not os.path.exists(path):
            return SessionState(session_id=os.urandom(8).hex())
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return SessionState(**data)


class SessionShell:
    """Manages wake word detection and session lifecycle."""

    def __init__(self, bus: Optional[EventBus] = None,
                 wake_word: Optional[str] = None,
                 state_path: str = "session_state.json") -> None:
        self.bus = bus or get_event_bus()
        self.wake_word = wake_word
        self.state_path = state_path
        self._lock = threading.RLock()
        self._awake = wake_word is None  # awake by default if no wake word
        self._state = SessionState.load(state_path) if os.path.exists(state_path) \
            else SessionState(session_id=os.urandom(8).hex())
        self._on_wake: Optional[Callable[[], None]] = None

    @property
    def is_awake(self) -> bool:
        with self._lock:
            return self._awake

    def set_wake_word(self, word: Optional[str]) -> None:
        with self._lock:
            self.wake_word = word
            self._awake = word is None

    def set_on_wake(self, callback: Callable[[], None]) -> None:
        self._on_wake = callback

    def process_transcript(self, text: str) -> bool:
        """Feed a transcript to the shell.

        Returns True if the transcript should be processed as a command
        (i.e. we're awake and the wake word, if any, was spoken).
        """
        if not text:
            return False
        lowered = text.lower().strip()

        with self._lock:
            if not self._awake:
                # Waiting for wake word.
                if self.wake_word and self.wake_word.lower() in lowered:
                    self._awake = True
                    self._state.last_active_at = time.time()
                    self._state.turn_count += 1
                    self._state.save(self.state_path)
                    if self._on_wake:
                        try:
                            self._on_wake()
                        except Exception:  # noqa: BLE001
                            pass
                    # Strip the wake word from the text for downstream.
                    return False  # wake word spoken; wait for next utterance
                return False
            else:
                # Already awake — process as command.
                self._state.last_active_at = time.time()
                self._state.turn_count += 1
                self._state.history.append({
                    "text": text,
                    "at": time.time(),
                })
                self._state.save(self.state_path)
                return True

    def sleep(self) -> None:
        """Put the shell to sleep (awaits wake word)."""
        with self._lock:
            self._awake = False

    def wake(self) -> None:
        """Force the shell awake."""
        with self._lock:
            self._awake = True

    def state(self) -> SessionState:
        with self._lock:
            return self._state


_SHELL: Optional[SessionShell] = None


def get_session_shell() -> SessionShell:
    global _SHELL
    if _SHELL is None:
        _SHELL = SessionShell()
    return _SHELL
