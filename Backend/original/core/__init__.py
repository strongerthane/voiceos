"""VoiceOS core architecture modules."""

import os
import subprocess
import time
from datetime import datetime
from typing import Dict, Any, Optional

from state import CompactState
from verify import (
    VerificationResult,
    command_succeeds,
    file_exists,
    output_contains,
    verify_execution_result,
)

from .event_bus import EventBus, Event, get_event_bus


class TaskItem:
    """Represents a task in the VoiceOS system"""

    def __init__(self, id: str, description: str, command: str,
                 verification_config: Dict[str, Any]):
        self.id = id
        self.task_id = id                       # alias kept for older call sites
        self.description = description
        self.command = command
        self.verification_config = verification_config
        self.status = "pending"                 # Task is pending by default
        self.completed = False
        self.start_time = None                  # set when execution begins
        self.last_verification = None          # latest verification result

    def update_status(self, new_status: str):
        """Update task status descriptor"""
        self.status = new_status
        if new_status in ('PASS', 'FAIL', 'ERROR'):
            self.completed = True

    # Backward-compatible alias (older code called status_update)
    def status_update(self, new_status: str):
        self.update_status(new_status)

    def update_verification_status(self, verification_result):
        """Update task with latest verification result (dataclass or dict)"""
        if isinstance(verification_result, dict):
            self.last_verification = dict(verification_result)
        else:
            self.last_verification = verification_result


class VoiceOSWorkflow:
    """Core workflow orchestrator with verification integration"""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.tasks: Dict[str, TaskItem] = {}
        self.state = CompactState()
        self._build_initial_components()

    def _build_initial_components(self):
        """Create initial verification components"""
        self.base_verifiers = {
            'default': command_succeeds(""),
        }

    def add_task(self, task_id: str, description: str, command: str,
                 verification_type: str = "command_succeeds",
                 verification_config: Optional[Dict[str, Any]] = None) -> TaskItem:
        """
        Add a new task to the system.

        Args:
            task_id: Unique task identifier
            description: Human-readable description
            command: Shell command to execute (or path, for file_exists)
            verification_type: One of 'command_succeeds'|'file_exists'|'output_contains'
            verification_config: Optional full verification config; overrides type
        """
        task = TaskItem(
            id=task_id,
            description=description,
            command=command,
            verification_config=self._make_verifier_config(verification_type, command,
                                                           verification_config)
        )
        self.tasks[task_id] = task
        return task

    def _make_verifier_config(self, verifier_type: str, command: str,
                              verification_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Create verifier configuration based on type"""
        if isinstance(verification_config, dict) and verification_config.get("type"):
            return dict(verification_config)   # full config supplied by the caller
        if verifier_type == "command_succeeds":
            return command_succeeds(command)
        elif verifier_type == "file_exists":
            # for this type the 'command' slot carries the path to check
            return file_exists(command)
        elif verifier_type == "output_contains":
            # requires an explicit verification_config with file_path/content;
            # a misconfigured dict yields an honest FAIL from the engine
            return output_contains("", "")
        else:
            return command_succeeds(command)

    def execute_task(self, task_id: str) -> VerificationResult:
        """Execute a task and return verification result"""
        if task_id not in self.tasks:
            return VerificationResult(
                status="ERROR",
                task_id=task_id,
                description=f"Task {task_id} not found"
            )

        task = self.tasks[task_id]
        task.start_time = time.time()
        self.state.set_active_step(task_id)

        try:
            result = verify_execution_result(
                task.verification_config,
                task_id,
                working_dir=self.config.get("working_dir", "")
            )
        except Exception as e:
            # the engine converts normal failures into ERROR results itself;
            # this guard covers a fundamentally broken config (e.g. None)
            result = VerificationResult(
                status="ERROR",
                task_id=task_id,
                description=f"Verification engine raised: {e}",
                error_indicators={"exception": str(e)}
            )

        task.update_status(result.status)
        task.update_verification_status(result)
        self.state.record_status(result.status)
        self.state.set_active_step(None)

        return result

    def get_task_status(self, task_id: str) -> str:
        """Get current status of a task"""
        task = self.tasks.get(task_id)
        return task.status if task else "not_found"

    def get_tasks_by_status(self, status: str) -> list:
        """Get all tasks with a given status"""
        return [task_id for task_id, task in self.tasks.items()
                if getattr(task, 'status', '') == status]


__all__ = [
    "EventBus",
    "Event",
    "get_event_bus",
    "TaskItem",
    "VoiceOSWorkflow",
]
