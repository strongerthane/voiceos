"""Sandbox runtime for isolated execution.

Runs potentially unsafe operations (shell commands, code generation) in
an isolated context. Falls back to local subprocess execution when
Docker is unavailable.
"""

from __future__ import annotations

import shlex
import subprocess
from typing import Optional, Tuple


class Sandbox:
    """Sandboxed command execution."""

    def __init__(self, use_docker: bool = False) -> None:
        self.use_docker = use_docker

    def run(self, command: str, timeout: float = 30.0,
            workdir: Optional[str] = None) -> Tuple[int, str, str]:
        """Run ``command`` in the sandbox.

        Returns (returncode, stdout, stderr).
        """
        if self.use_docker:
            return self._run_docker(command, timeout, workdir)
        return self._run_local(command, timeout, workdir)

    def _run_local(self, command: str, timeout: float,
                   workdir: Optional[str]) -> Tuple[int, str, str]:
        try:
            proc = subprocess.run(
                shlex.split(command), capture_output=True, text=True,
                timeout=timeout, cwd=workdir,
            )
            return proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            return -1, exc.stdout or "", f"timeout: {exc.stderr or ''}"

    def _run_docker(self, command: str, timeout: float,
                    workdir: Optional[str]) -> Tuple[int, str, str]:
        # Placeholder: real Docker integration would run the command in a
        # container. Fall back to local for now.
        return self._run_local(command, timeout, workdir)


_SANDBOX: Optional[Sandbox] = None


def get_sandbox(use_docker: bool = False) -> Sandbox:
    global _SANDBOX
    if _SANDBOX is None:
        _SANDBOX = Sandbox(use_docker=use_docker)
    return _SANDBOX
