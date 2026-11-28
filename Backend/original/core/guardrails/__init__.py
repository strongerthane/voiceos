"""VoiceOS guardrails — permission and safety policies.

Warn / hard-stop / allow policies for potentially sensitive actions
(opening apps, running commands, sending email, etc.).
"""

from .guardrails import GuardrailEngine, GuardrailAction, GuardrailResult

__all__ = [
    "GuardrailEngine",
    "GuardrailAction",
    "GuardrailResult",
]
