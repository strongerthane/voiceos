"""Guardrail engine: warn / hard-stop / allow policies for actions.

The engine evaluates an intent/action against configured rules and
returns a GuardrailAction: ALLOW, WARN, or HARD_STOP. The caller decides
whether to prompt the user or block the action.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional


class GuardrailAction(Enum):
    ALLOW = "allow"
    WARN = "warn"
    HARD_STOP = "hard-stop"


@dataclass
class GuardrailResult:
    action: GuardrailAction
    reason: str
    intent: Dict[str, Any] = field(default_factory=dict)


class GuardrailEngine:
    """Evaluates intents against safety rules."""

    def __init__(self, safety_mode: str = "warn",
                 blocked_domains: Optional[List[str]] = None,
                 require_confirmation: bool = False,
                 custom_rules: Optional[List[Callable[[Dict[str, Any]],
                                                      GuardrailAction]]] = None) -> None:
        self.safety_mode = safety_mode  # "warn" | "hard-stop" | "allow"
        self.blocked_domains = set(blocked_domains or [])
        self.require_confirmation = require_confirmation
        self.custom_rules = list(custom_rules or [])

    def evaluate(self, intent: Dict[str, Any]) -> GuardrailResult:
        action = intent.get("action", "")
        target = str(intent.get("target") or "")
        query = str(intent.get("query") or "")

        # Custom rules first.
        for rule in self.custom_rules:
            result = rule(intent)
            if result != GuardrailAction.ALLOW:
                return GuardrailResult(
                    action=result,
                    reason="custom rule",
                    intent=intent,
                )

        # Blocked domains.
        if action in {"open_url", "search", "site_search"}:
            for domain in self.blocked_domains:
                if domain in target or domain in query:
                    return GuardrailResult(
                        action=GuardrailAction.HARD_STOP,
                        reason=f"blocked domain: {domain}",
                        intent=intent,
                    )

        # Destructive/system actions.
        if action in {"run_command", "claude_create"}:
            if self.safety_mode == "hard-stop":
                return GuardrailResult(
                    action=GuardrailAction.HARD_STOP,
                    reason=f"{action} requires confirmation in hard-stop mode",
                    intent=intent,
                )
            if self.safety_mode == "warn" or self.require_confirmation:
                return GuardrailResult(
                    action=GuardrailAction.WARN,
                    reason=f"{action} may affect the system",
                    intent=intent,
                )

        # Default: allow.
        return GuardrailResult(
            action=GuardrailAction.ALLOW,
            reason="ok",
            intent=intent,
        )


_ENGINE: Optional[GuardrailEngine] = None


def get_guardrail_engine(
    safety_mode: str = "warn",
    blocked_domains: Optional[List[str]] = None,
    require_confirmation: bool = False,
) -> GuardrailEngine:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = GuardrailEngine(
            safety_mode=safety_mode,
            blocked_domains=blocked_domains,
            require_confirmation=require_confirmation,
        )
    return _ENGINE
