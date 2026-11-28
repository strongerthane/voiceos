"""Async event bus for VoiceOS.

Publish/subscribe bus with typed events. Subscribers are callables that
receive an ``Event``. Publishing is fire-and-forget; exceptions in one
subscriber do not prevent others from running.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from typing import Any, Callable, Dict, List

from core.events.events import Event


class EventBus:
    """In-process pub/sub event bus.

    Thread-safe: subscribers can be added/removed from any thread, and
    events can be published from any thread. Handlers are invoked on the
    calling thread synchronously (the caller is responsible for dispatching
    to a UI thread if needed).
    """

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[Callable[[Event], None]]] = defaultdict(list)
        self._lock = threading.RLock()
        self._history: List[Event] = []
        self._max_history = 1000

    def subscribe(self, event_type: str, handler: Callable[[Event], None]) -> None:
        """Register ``handler`` for events of ``event_type``."""
        with self._lock:
            self._subscribers[event_type].append(handler)

    def unsubscribe(self, event_type: str,
                    handler: Callable[[Event], None]) -> None:
        """Remove ``handler`` from ``event_type`` subscribers."""
        with self._lock:
            handlers = self._subscribers.get(event_type, [])
            if handler in handlers:
                handlers.remove(handler)

    def publish(self, event: Event) -> None:
        """Publish ``event`` to all matching subscribers.

        Handlers are called synchronously. Exceptions in one handler are
        caught and printed so other handlers still run.
        """
        with self._lock:
            self._trim_history_locked()
            self._history.append(event)
            handlers = list(self._subscribers.get(event.type, []))
            wildcard = list(self._subscribers.get("*", []))

        for handler in handlers + wildcard:
            try:
                handler(event)
            except Exception as exc:  # noqa: BLE001
                print(f"[EventBus] handler error for {event.type}: {exc}",
                      flush=True)

    def publish_sync(self, event_type: str, **payload: Any) -> None:
        """Convenience: build and publish an ``Event`` inline."""
        self.publish(Event(type=event_type, payload=dict(payload)))

    def history(self, event_type: Optional[str] = None,
                limit: int = 50) -> List[Event]:
        """Return recent events, optionally filtered by type."""
        with self._lock:
            events = self._history
        if event_type is not None:
            events = [e for e in events if e.type == event_type]
        return events[-limit:]

    def _trim_history_locked(self) -> None:
        if len(self._history) >= self._max_history:
            self._history = self._history[-self._max_history // 2:]


_BUS: Optional[EventBus] = None


def get_event_bus() -> EventBus:
    global _BUS
    if _BUS is None:
        _BUS = EventBus()
    return _BUS
