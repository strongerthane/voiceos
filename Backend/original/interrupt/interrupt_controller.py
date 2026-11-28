"""Interrupt controller.

Allows the user to barge in and stop VoiceOS mid-speech or mid-action.
Integrates with the event bus (INTERRUPT events) and the orchestrator.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from core.event_bus import EventBus, get_event_bus
from core.events.events import INTERRUPT


class InterruptController:
    """Tracks interrupt state and notifies subscribers.

    ``request_interrupt()`` sets the interrupted flag and publishes an
    INTERRUPT event. Subscribers (TTS, audio capture, action execution)
    check ``is_interrupted()`` and stop early.
    """

    def __init__(self, bus: Optional[EventBus] = None) -> None:
        self.bus = bus or get_event_bus()
        self._lock = threading.RLock()
        self._interrupted = False
        self._on_interrupt: Optional[Callable[[], None]] = None

    def request_interrupt(self) -> None:
        """Signal an interrupt. TTS/audio/action should stop immediately."""
        with self._lock:
            self._interrupted = True
        self.bus.publish_sync(INTERRUPT, request_id="interrupt")
        if self._on_interrupt:
            try:
                self._on_interrupt()
            except Exception:  # noqa: BLE001
                pass

    def is_interrupted(self) -> bool:
        with self._lock:
            return self._interrupted

    def reset(self) -> None:
        """Clear the interrupt flag (call at the start of a new turn)."""
        with self._lock:
            self._interrupted = False

    def set_on_interrupt(self, callback: Callable[[], None]) -> None:
        """Set a callback invoked whenever an interrupt is requested."""
        self._on_interrupt = callback


_CONTROLLER: Optional[InterruptController] = None


def get_interrupt_controller() -> InterruptController:
    global _CONTROLLER
    if _CONTROLLER is None:
        _CONTROLLER = InterruptController()
    return _CONTROLLER
