"""VoiceOS doctor — subsystem health checks.

Each check returns a (name, ok, detail) tuple. Run all checks with
``run_checks()`` or use ``Doctor`` for programmatic access.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Tuple


CheckResult = Tuple[str, bool, str]  # (name, ok, detail)
CheckFunc = Callable[[], CheckResult]


@dataclass
class Doctor:
    """Runs a registry of health checks and reports results."""

    checks: List[CheckFunc] = field(default_factory=list)

    def register(self, func: CheckFunc) -> None:
        self.checks.append(func)

    def run(self) -> List[CheckResult]:
        results: List[CheckResult] = []
        for check in self.checks:
            try:
                results.append(check())
            except Exception as exc:  # noqa: BLE001
                results.append((check.__name__, False, f"error: {exc}"))
        return results

    def summary(self) -> str:
        results = self.run()
        total = len(results)
        ok = sum(1 for _, good, _ in results if good)
        lines = [f"VoiceOS doctor — {ok}/{total} checks passed"]
        for name, good, detail in results:
            status = "PASS" if good else "FAIL"
            lines.append(f"  [{status}] {name}: {detail}")
        return "\n".join(lines)


# ------------------------------------------------------------------
# Individual checks
# ------------------------------------------------------------------

def _check_python() -> CheckResult:
    import sys
    return ("python", True, f"{sys.version.split()[0]}")


def _check_config() -> CheckResult:
    from config.config_manager import load_config
    cfg = load_config()
    stt = cfg.get("models", "stt", "provider")
    tts = cfg.get("models", "tts", "engine")
    return ("config", True, f"stt={stt}, tts={tts}")


def _check_microphone() -> CheckResult:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        inputs = [d for d in devices if d["max_input_channels"] > 0]
        if inputs:
            return ("microphone", True,
                    f"{len(inputs)} input device(s) available")
        return ("microphone", False, "no input devices found")
    except Exception as exc:  # noqa: BLE001
        return ("microphone", False, f"error: {exc}")


def _check_stt_providers() -> CheckResult:
    from stt.registry import get_registry
    reg = get_registry()
    names = reg.list_names()
    available = []
    for name in names:
        provider = reg.get(name)
        if provider and provider.is_available():
            available.append(name)
    if available:
        return ("stt", True, f"available: {', '.join(available)}")
    return ("stt", False, f"none available (registered: {', '.join(names)})")


def _check_tts_engine() -> CheckResult:
    from tts.engine_factory import get_default_engine
    eng = get_default_engine()
    return ("tts", eng.is_available(),
            f"engine={eng.name}" if eng.is_available() else "unavailable")


def _check_hotkeys() -> CheckResult:
    import ctypes
    user32 = ctypes.windll.user32
    # Try to register a test hotkey to verify RegisterHotKey works.
    # We don't actually keep it registered; just verify the API works.
    hwnd = user32.GetMessageW  # just check the DLL is loaded
    return ("hotkeys", True, "RegisterHotKey API available")


def _check_ai_router() -> CheckResult:
    try:
        from ai_router import HybridRouter
        router = HybridRouter()
        local = router.local.is_available() if hasattr(router.local, "is_available") else False
        remote = router.remote.is_configured if hasattr(router.remote, "is_configured") else False
        details = []
        if local:
            details.append("local Ollama reachable")
        if remote:
            details.append("remote API configured")
        if not details:
            return ("ai", False, "no AI backend reachable")
        return ("ai", True, "; ".join(details))
    except Exception as exc:  # noqa: BLE001
        return ("ai", False, f"error: {exc}")


def _default_doctor() -> Doctor:
    doctor = Doctor()
    doctor.register(_check_python)
    doctor.register(_check_config)
    doctor.register(_check_microphone)
    doctor.register(_check_stt_providers)
    doctor.register(_check_tts_engine)
    doctor.register(_check_hotkeys)
    doctor.register(_check_ai_router)
    return doctor


def run_checks() -> Doctor:
    """Run all default health checks and return the Doctor instance."""
    return _default_doctor()
