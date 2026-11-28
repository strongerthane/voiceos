"""Pluggable STT provider registry.

Providers are registered by name and resolved lazily. The registry supports
a default provider name and a fallback chain so transcription can degrade
gracefully when one backend is unavailable (e.g. no API key, missing DLL).
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Protocol


class STTProvider(Protocol):
    """A speech-to-text provider.

    ``transcribe(audio_bytes, sample_rate) -> str`` returns the transcript
    or raises an exception if it cannot handle the audio.
    """

    name: str

    def transcribe(self, audio_bytes: bytes, sample_rate: int) -> str:  # noqa: D401
        """Transcribe raw 16-bit mono PCM audio bytes at ``sample_rate`` Hz."""
        ...

    def is_available(self) -> bool:  # noqa: D401
        """Return True if this provider can transcribe right now."""
        ...


class STTRegistry:
    """Registry of STT providers with a preference order and fallback chain."""

    def __init__(self) -> None:
        self._providers: Dict[str, STTProvider] = {}
        self._preference: List[str] = []
        self._default: Optional[str] = None

    def register(self, provider: STTProvider, preferred: bool = False,
                 default: bool = False) -> None:
        """Register a provider.

        ``preferred`` adds it to the preference list (in call order).
        ``default`` sets it as the default provider.
        """
        self._providers[provider.name] = provider
        if preferred and provider.name not in self._preference:
            self._preference.append(provider.name)
        if default:
            self._default = provider.name

    def get(self, name: str) -> Optional[STTProvider]:
        return self._providers.get(name)

    def list_names(self) -> List[str]:
        return list(self._providers.keys())

    def preferred(self) -> List[str]:
        """Return providers in preference order, then any unregistered ones."""
        order = list(self._preference)
        for name in self._providers:
            if name not in order:
                order.append(name)
        return order

    def default(self) -> Optional[str]:
        return self._default

    def transcribe(self, audio_bytes: bytes, sample_rate: int,
                   provider_name: Optional[str] = None) -> str:
        """Transcribe using the specified provider, falling back through the
        preference chain if the first choice fails or is unavailable."""
        names: List[str]
        if provider_name:
            names = [provider_name]
        elif self._default:
            names = [self._default]
        else:
            names = self.preferred()

        last_error: Optional[Exception] = None
        for name in names:
            provider = self._providers.get(name)
            if provider is None:
                continue
            if not provider.is_available():
                continue
            try:
                return provider.transcribe(audio_bytes, sample_rate)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue

        if last_error is not None:
            raise last_error
        raise ValueError("No STT provider available")


_REGISTRY: Optional[STTRegistry] = None


def get_registry() -> STTRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = STTRegistry()
    return _REGISTRY


def register_provider(provider: STTProvider, preferred: bool = False,
                      default: bool = False) -> None:
    get_registry().register(provider, preferred=preferred, default=default)
