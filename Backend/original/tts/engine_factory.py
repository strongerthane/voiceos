"""TTS engine factory and abstract base engine.

Engines implement ``speak(text) -> bool``. The factory selects the best
available engine: Windows SAPI (always available) as default, with Kokoro
or Coqui as optional upgrades.
"""

from __future__ import annotations

from typing import Optional


class TTSEngine:
    """Abstract text-to-speech engine."""

    name: str = "base"

    def speak(self, text: str, rate: int = 1) -> bool:
        """Speak ``text`` aloud. Returns True on success."""
        raise NotImplementedError

    def is_available(self) -> bool:
        """Return True if this engine can speak right now."""
        return True


class SAPIEngine(TTSEngine):
    """Windows System.Speech (SAPI) engine — zero install, always available."""

    name = "sapi"

    def speak(self, text: str, rate: int = 1) -> bool:
        if not text:
            return False
        safe = str(text).replace("'", "").replace('"', "")
        import subprocess
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Add-Type -AssemblyName System.Speech; "
                 "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                 f"$s.Rate = {rate}; $s.Speak('{safe}')"],
                check=False,
                timeout=max(15, len(safe) // 8),
                capture_output=True,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False


def create_engine(name: Optional[str] = None) -> TTSEngine:
    """Create the best available TTS engine.

    Prefers the named engine if available, otherwise falls back to SAPI.
    """
    if name == "sapi":
        return SAPIEngine()
    # Try optional engines first if requested.
    if name:
        try:
            from tts.registry import get_registry
            eng = get_registry().get(name)
            if eng is not None and eng.is_available():
                return eng
        except Exception:
            pass
    return SAPIEngine()


def get_default_engine() -> TTSEngine:
    """Return the default TTS engine (SAPI on Windows)."""
    return SAPIEngine()


__all__ = [
    "TTSEngine",
    "SAPIEngine",
    "create_engine",
    "get_default_engine",
]
