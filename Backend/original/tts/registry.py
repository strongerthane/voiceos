"""Pluggable TTS engine registry."""

from __future__ import annotations

from typing import Dict, List, Optional, Protocol


class TTSEngineProtocol(Protocol):
    """A text-to-speech engine."""

    name: str

    def speak(self, text: str, rate: int = 1) -> bool: ...
    def is_available(self) -> bool: ...


class TTSRegistry:
    def __init__(self) -> None:
        self._engines: Dict[str, TTSEngineProtocol] = {}
        self._default: Optional[str] = None

    def register(self, engine: TTSEngineProtocol, default: bool = False) -> None:
        self._engines[engine.name] = engine
        if default:
            self._default = engine.name

    def get(self, name: str) -> Optional[TTSEngineProtocol]:
        return self._engines.get(name)

    def list_names(self) -> List[str]:
        return list(self._engines.keys())

    def default(self) -> Optional[str]:
        return self._default


_REGISTRY: Optional[TTSRegistry] = None


def get_registry() -> TTSRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = TTSRegistry()
    return _REGISTRY


def register_engine(engine: TTSEngineProtocol, default: bool = False) -> None:
    get_registry().register(engine, default=default)
