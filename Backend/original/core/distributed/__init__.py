"""Distributed workers for VoiceOS (optional, requires Redis + Docker).

Provides a task queue for offloading heavy work (large transcription,
AI generation) to worker processes/containers.
"""

from .worker import DistributedWorker, get_worker

__all__ = [
    "DistributedWorker",
    "get_worker",
]
