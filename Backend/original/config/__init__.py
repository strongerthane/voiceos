"""VoiceOS configuration management.

YAML-based config (config/voiceos.yaml) with environment variable overrides
and a template for users to copy and customize.
"""

from .config_manager import ConfigManager, load_config

__all__ = [
    "ConfigManager",
    "load_config",
]
