"""Orchestrator for request lifecycle management.

Tracks the execution of voice/AI requests through the pipeline: intent
parsing → action execution → AI response → TTS. Records metrics, execution
history, and supports interrupt/barge-in via the event bus.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.event_bus import EventBus, get_event_bus
from core.events.events import (
    ACTION_ERROR, ACTION_EXECUTED, INTENT_PARSED, SPEECH_TRANSCRIBED,
    TTS_DONE, TTS_SPEAK,
)


@dataclass
class ExecutionRecord:
    """A single request's journey through the pipeline."""

    request_id: str
    text: str
    started_at: float = field(default_factory=time.monotonic)
    completed_at: Optional[float] = None
    intent: Optional[Dict[str, Any]] = None
    action_result: Optional[Dict[str, Any]] = None
    ai_answer: Optional[str] = None
    path: Optional[str] = None  # "deterministic" | "ai" | "ai-suggested"
    ok: bool = False
    error: Optional[str] = None
    metrics: Dict[str, float] = field(default_factory=dict)

    def finish(self, ok: bool, error: Optional[str] = None) -> None:
        self.completed_at = time.monotonic()
        self.ok = ok
        self.error = error
        if self.completed_at and self.started_at:
            self.metrics["duration_ms"] = (self.completed_at - self.started_at) * 1000.0


class OrchestratorConfig:
    """Configuration for the orchestrator."""

    def __init__(self,
                 enable_interrupts: bool = True,
                 max_execution_time: float = 30.0,
                 enable_workspace_isolation: bool = False,
                 enable_agent_memory: bool = True,
                 safety_mode: str = "warn",
                 turn_policy: str = "single") -> None:
        self.enable_interrupts = enable_interrupts
        self.max_execution_time = max_execution_time
        self.enable_workspace_isolation = enable_workspace_isolation
        self.enable_agent_memory = enable_agent_memory
        self.safety_mode = safety_mode  # "warn" | "hard-stop" | "allow"
        self.turn_policy = turn_policy  # "single" | "continuous"


class Orchestrator:
    """Coordinates the request lifecycle and tracks metrics/history."""

    def __init__(self, config: Optional[OrchestratorConfig] = None,
                 bus: Optional[EventBus] = None) -> None:
        self.config = config or OrchestratorConfig()
        self.bus = bus or get_event_bus()
        self._lock = threading.RLock()
        self._records: Dict[str, ExecutionRecord] = {}
        self._active_id: Optional[str] = None
        self._interrupted: bool = False

    # ------------------------------------------------------------------
    def start_request(self, request_id: str, text: str) -> ExecutionRecord:
        """Begin tracking a new request."""
        with self._lock:
            record = ExecutionRecord(request_id=request_id, text=text)
            self._records[request_id] = record
            self._active_id = request_id
            self._interrupted = False
            self.bus.publish_sync(SPEECH_TRANSCRIBED, request_id=request_id,
                                  text=text)
            return record

    def record_intent(self, request_id: str, intent: Dict[str, Any]) -> None:
        with self._lock:
            record = self._records.get(request_id)
            if record:
                record.intent = intent
            self.bus.publish_sync(INTENT_PARSED, request_id=request_id,
                                  intent=intent)

    def record_action(self, request_id: str, result: Dict[str, Any]) -> None:
        with self._lock:
            record = self._records.get(request_id)
            if record:
                record.action_result = result
                record.ok = bool(result.get("ok"))
                record.path = result.get("path", record.path)
        ok = bool(result.get("ok"))
        self.bus.publish_sync(ACTION_EXECUTED if ok else ACTION_ERROR,
                              request_id=request_id, result=result)

    def record_ai_answer(self, request_id: str, answer: str,
                         path: Optional[str] = None) -> None:
        with self._lock:
            record = self._records.get(request_id)
            if record:
                record.ai_answer = answer
                if path:
                    record.path = path
        self.bus.publish_sync(TTS_SPEAK, request_id=request_id, text=answer)

    def record_tts_done(self, request_id: str) -> None:
        self.bus.publish_sync(TTS_DONE, request_id=request_id)

    def finish_request(self, request_id: str, ok: bool,
                       error: Optional[str] = None) -> None:
        with self._lock:
            record = self._records.get(request_id)
            if record:
                record.finish(ok, error)

    def interrupt(self) -> None:
        """Signal an interrupt (barge-in). Stops the current active request."""
        with self._lock:
            self._interrupted = True
            active = self._active_id
        if active:
            self.bus.publish_sync(INTERRUPT, request_id=active)

    def is_interrupted(self) -> bool:
        with self._lock:
            return self._interrupted

    def reset_interrupt(self) -> None:
        with self._lock:
            self._interrupted = False

    def get_record(self, request_id: str) -> Optional[ExecutionRecord]:
        with self._lock:
            return self._records.get(request_id)

    def history(self, limit: int = 50) -> List[ExecutionRecord]:
        with self._lock:
            records = sorted(self._records.values(),
                             key=lambda r: r.started_at, reverse=True)
        return records[:limit]

    def metrics(self) -> Dict[str, Any]:
        with self._lock:
            records = list(self._records.values())
        total = len(records)
        if total == 0:
            return {"total": 0}
        ok_count = sum(1 for r in records if r.ok)
        durations = [r.metrics.get("duration_ms", 0) for r in records
                     if r.metrics.get("duration_ms")]
        avg_duration = (sum(durations) / len(durations)) if durations else 0
        return {
            "total": total,
            "ok": ok_count,
            "failed": total - ok_count,
            "success_rate": ok_count / total,
            "avg_duration_ms": avg_duration,
        }


_ORCHESTRATOR: Optional[Orchestrator] = None


def get_orchestrator() -> Orchestrator:
    global _ORCHESTRATOR
    if _ORCHESTRATOR is None:
        _ORCHESTRATOR = Orchestrator()
    return _ORCHESTRATOR
