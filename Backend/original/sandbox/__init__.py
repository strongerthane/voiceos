"""Sandbox runtime for VoiceOS (optional).

Provides isolated execution for potentially unsafe operations (running
CLI commands, code generation via Claude Code). Falls back to local
execution when Docker is unavailable.
"""

from .sandbox import Sandbox, get_sandbox

__all__ = [
    "Sandbox",
    "get_sandbox",
]
