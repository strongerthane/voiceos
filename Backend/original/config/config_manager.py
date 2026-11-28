"""ConfigManager: YAML config with environment variable overrides.

Loads ``config/voiceos.yaml`` (or a user-supplied path), merges environment
variable overrides (``VOICEOS_<SECTION>_<KEY>``), and provides typed access.
Falls back to sensible defaults if the YAML file is missing.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

try:
    import yaml  # type: ignore
    _HAS_YAML = True
except ImportError:  # pragma: no cover - yaml may not be installed
    _HAS_YAML = False


DEFAULTS: Dict[str, Any] = {
    "environment": {"name": "development", "debug": False},
    "models": {
        "stt": {"provider": "google", "model": "base", "device": "cpu"},
        "tts": {"engine": "sapi", "rate": 1},
        "llm": {"provider": "api", "model": "gpt-4o-mini",
                "api_base": "", "api_key": ""},
    },
    "voice": {
        "sample_rate": 16000,
        "channels": 1,
        "vad_threshold": 150.0,
        "timeout": 3.0,
        "phrase_time_limit": 5.0,
        "silence_end_sec": 1.0,
    },
    "agents": {
        "default_agent": "voice_assistant",
        "max_execution_time": 30.0,
        "enable_interrupts": True,
    },
    "guardrails": {
        "safety_mode": "warn",
        "require_confirmation": False,
        "blocked_domains": [],
    },
    "session": {
        "wake_word": None,
        "persist_history": True,
        "max_history": 1000,
    },
    "skills": {
        "enabled": True,
        "skills_dir": "skills",
    },
    "logging": {
        "level": "INFO",
        "file": "voiceos.log",
    },
    "performance": {
        "change_detection": True,
        "adaptive_interval": True,
        "min_interval_ms": 16,
        "max_interval_ms": 66,
    },
}


class ConfigManager:
    """Loads and provides access to VoiceOS configuration."""

    def __init__(self, config_path: Optional[str] = None) -> None:
        self.config_path = config_path or "config/voiceos.yaml"
        self._config: Dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        self._config = self._deep_copy(DEFAULTS)
        if os.path.exists(self.config_path) and _HAS_YAML:
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    file_cfg = yaml.safe_load(f) or {}
                if isinstance(file_cfg, dict):
                    self._config = self._deep_merge(self._config, file_cfg)
            except Exception as exc:  # noqa: BLE001
                print(f"[Config] failed to load {self.config_path}: {exc}",
                      flush=True)
        self._apply_env_overrides()

    def _deep_copy(self, obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: self._deep_copy(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self._deep_copy(v) for v in obj]
        return obj

    def _deep_merge(self, base: Dict[str, Any],
                    override: Dict[str, Any]) -> Dict[str, Any]:
        result = dict(base)
        for key, value in override.items():
            if (key in result and isinstance(result[key], dict)
                    and isinstance(value, dict)):
                result[key] = self._deep_merge(result[key], value)
            else:
                result[key] = value
        return result

    def _apply_env_overrides(self) -> None:
        """Apply VOICEOS_SECTION_KEY environment variables as overrides."""
        for env_key, env_value in os.environ.items():
            if not env_key.startswith("VOICEOS_"):
                continue
            parts = env_key[len("VOICEOS_"):].lower().split("_")
            if len(parts) < 2:
                continue
            section, *key_parts = parts
            key = "_".join(key_parts)
            # Coerce string env values to match existing type.
            target = self._config.get(section, {})
            if isinstance(target, dict) and key in target:
                existing = target[key]
                if isinstance(existing, bool):
                    target[key] = env_value.lower() in ("1", "true", "yes")
                elif isinstance(existing, int):
                    try:
                        target[key] = int(env_value)
                    except ValueError:
                        pass
                elif isinstance(existing, float):
                    try:
                        target[key] = float(env_value)
                    except ValueError:
                        pass
                else:
                    target[key] = env_value
            else:
                # Create new section/key.
                self._config.setdefault(section, {})[key] = env_value

    def get(self, section: str, key: str,
            default: Any = None) -> Any:
        """Get a config value: config[section][key]."""
        return self._config.get(section, {}).get(key, default)

    def get_section(self, section: str) -> Dict[str, Any]:
        """Return an entire config section."""
        return dict(self._config.get(section, {}))

    def as_dict(self) -> Dict[str, Any]:
        """Return a deep copy of the full config."""
        return self._deep_copy(self._config)

    def set(self, section: str, key: str, value: Any) -> None:
        """Set a config value at runtime."""
        self._config.setdefault(section, {})[key] = value


_CONFIG: Optional[ConfigManager] = None


def load_config(config_path: Optional[str] = None) -> ConfigManager:
    global _CONFIG
    if _CONFIG is None or config_path is not None:
        _CONFIG = ConfigManager(config_path)
    return _CONFIG
