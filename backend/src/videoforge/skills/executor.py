"""Secure subprocess execution (section D, J).

All external tools are invoked through :class:`ToolExecutor`. It:

* enforces an allow-list of executables (never ``sh -c``),
* runs with a wall-clock timeout from configuration,
* captures stdout/stderr (truncated) for the audit log,
* never inherits the parent environment's secrets wholesale, and
* raises :class:`~videoforge.core.exceptions.ToolPermissionError` before any
  process is spawned for a forbidden executable.
"""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from typing import Sequence

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import MediaProcessingError, ToolPermissionError
from videoforge.core.logging import get_logger
from videoforge.core.security import build_command, mask_secret, quote_command
from videoforge.skills.permissions import PermissionPolicy

logger = get_logger(__name__)

_MAX_CAPTURE = 64 * 1024  # 64 KiB of captured output is plenty for tool logs.


@dataclass
class ToolResult:
    """Result of a subprocess invocation."""

    executable: str
    return_code: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool

    @property
    def ok(self) -> bool:
        return self.return_code == 0 and not self.timed_out


class ToolExecutor:
    """Runs allow-listed executables with arguments as a list (never a shell)."""

    def __init__(self, config: AppConfig, policy: PermissionPolicy | None = None) -> None:
        self.config = config
        self.policy = policy or PermissionPolicy()

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        cwd: str | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> ToolResult:
        """Invoke the tool described by *args* (first element = executable)."""
        command = build_command(list(args))
        if not command:
            raise ToolPermissionError("Empty command; refusing to execute")
        executable = command[0]
        self.policy.check_executable(executable)

        effective_timeout = timeout if timeout is not None else self.config.tool_execution_timeout_seconds
        # Start from a minimal, known-good environment instead of the parent's.
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", "/tmp"),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),  # Windows compatibility
            "SYSTEMDRIVE": os.environ.get("SYSTEMDRIVE", ""),
            "COMSPEC": os.environ.get("COMSPEC", ""),
        }
        if extra_env:
            env.update(extra_env)  # callers pass explicit, non-secret extras

        start = time.perf_counter()
        try:
            proc = subprocess.run(
                command,
                shell=False,
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=effective_timeout,
                text=True,
                errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            logger.warning(
                "tool timed out",
                executable=executable,
                timeout=effective_timeout,
                command=quote_command(command),
            )
            return ToolResult(
                executable=executable,
                return_code=-1,
                stdout=(exc.stdout or "")[:_MAX_CAPTURE] if isinstance(exc.stdout, str) else "",
                stderr=f"timed out after {effective_timeout}s",
                duration_ms=duration_ms,
                timed_out=True,
            )
        except FileNotFoundError as exc:
            raise MediaProcessingError(
                f"Executable {executable!r} not found",
                details={"executable": executable},
                cause=exc,
            ) from exc

        duration_ms = int((time.perf_counter() - start) * 1000)
        stdout = (proc.stdout or "")[:_MAX_CAPTURE]
        stderr = (proc.stderr or "")[:_MAX_CAPTURE]
        logger.info(
            "tool executed",
            executable=executable,
            return_code=proc.returncode,
            duration_ms=duration_ms,
            command=quote_command(command),
        )
        return ToolResult(
            executable=executable,
            return_code=proc.returncode,
            stdout=stdout,
            stderr=stderr,
            duration_ms=duration_ms,
            timed_out=False,
        )


def _masked_env_keys() -> list[str]:  # pragma: no cover - diagnostic helper
    return [mask_secret(k) for k in os.environ if any(t in k.lower() for t in ("token", "secret", "key"))]
