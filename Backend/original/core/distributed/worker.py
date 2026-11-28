"""Distributed worker stub.

Optional offloading of heavy tasks to Redis-backed workers. Falls back
to inline execution when Redis/Docker are unavailable.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional


class DistributedWorker:
    """Stub distributed worker.

    When Redis is available, tasks can be enqueued for background
    workers. Otherwise, tasks run inline (synchronous fallback).
    """

    def __init__(self) -> None:
        self._available = False
        try:
            import redis  # noqa: F401
            self._available = True
        except ImportError:
            pass

    @property
    def available(self) -> bool:
        return self._available

    def enqueue(self, func: Callable[..., Any], *args: Any,
                **kwargs: Any) -> Any:
        """Run ``func`` inline (fallback) or enqueue to a worker."""
        if self._available:
            # Real Redis enqueue would go here.
            pass
        return func(*args, **kwargs)


_WORKER: Optional[DistributedWorker] = None


def get_worker() -> DistributedWorker:
    global _WORKER
    if _WORKER is None:
        _WORKER = DistributedWorker()
    return _WORKER
