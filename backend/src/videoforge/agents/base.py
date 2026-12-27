"""Agent base contracts (section C).

Each of the thirteen specialist agents implements :class:`Agent` and speaks
there typed in/out contract:

* input:  :class:`AgentTask`
* output: :class:`AgentResult`

Agents never call each other directly; the :class:`~videoforge.agents.orchestrator.Orchestrator`
plans tasks and supplies their inputs. Agents get collaborators through
:class:`AgentDependencies` (dependency injection), which makes them testable
without a running application.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.logging import get_logger
from videoforge.core.resource_monitor import ResourceMonitor
from videoforge.skills.registry import SkillRegistry


@dataclass
class AgentTask:
    """Unit of work handed to an agent."""

    project_id: int
    instruction: str = ""
    inputs: dict[str, Any] = field(default_factory=dict)
    max_steps: int = 10
    timeout_seconds: float = 1800.0
    task_row_id: int | None = None  # set when persisted as a production_tasks row


@dataclass
class AgentResult:
    """Typed outcome of an agent run."""

    status: str  # success | failed | skipped
    output: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)
    error: str | None = None
    duration_ms: int = 0
    agent_name: str = ""

    @classmethod
    def ok(cls, *, output: dict[str, Any] | None = None, artifacts: list[str] | None = None,
           duration_ms: int = 0, agent_name: str = "") -> "AgentResult":
        return cls(status="success", output=output or {}, artifacts=artifacts or [],
                   duration_ms=duration_ms, agent_name=agent_name)

    @classmethod
    def failed(cls, *, error: str, output: dict[str, Any] | None = None,
               duration_ms: int = 0, agent_name: str = "") -> "AgentResult":
        return cls(status="failed", output=output or {}, artifacts=[], error=error,
                   duration_ms=duration_ms, agent_name=agent_name)

    @classmethod
    def skipped(cls, *, reason: str, agent_name: str = "") -> "AgentResult":
        return cls(status="skipped", output={"reason": reason}, agent_name=agent_name)


@dataclass
class AgentDependencies:
    """Collaborators every agent receives."""

    config: AppConfig
    registry: SkillRegistry
    resource_monitor: ResourceMonitor
    session_factory: Any = None  # videoforge.db.session.SessionFactory


class Agent(ABC):
    """Abstract base for the thirteen specialist agents."""

    #: Stable identifier used in the catalogue and logs.
    name: str = "abstract"
    display_name: str = "Abstract Agent"
    description: str = ""
    stage: str = "general"
    max_steps_default: int = 10

    def __init__(self, deps: AgentDependencies) -> None:
        self.deps = deps
        self.config = deps.config
        self.registry = deps.registry
        self.resource_monitor = deps.resource_monitor
        self.session_factory = deps.session_factory
        self.logger = get_logger(f"videoforge.agents.{self.name}")

    # ------------------------------------------------------------------
    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "stage": self.stage,
            "max_steps": self.max_steps_default,
            "agent_class": f"{self.__class__.__module__}.{self.__class__.__name__}",
        }

    def run(self, task: AgentTask) -> AgentResult:
        """Timed wrapper around :meth:`execute`; never raises to the caller."""
        start = time.perf_counter()
        self.logger.info("agent started", agent=self.name, project_id=task.project_id,
                         instruction=task.instruction[:200])
        try:
            result = self.execute(task)
        except Exception as exc:
            self.logger.exception("agent crashed", agent=self.name)
            result = AgentResult.failed(
                error=f"{exc.__class__.__name__}: {exc}", agent_name=self.name
            )
        if not result.duration_ms:
            result.duration_ms = int((time.perf_counter() - start) * 1000)
        if not result.agent_name:
            result.agent_name = self.name
        self.logger.info(
            "agent finished", agent=self.name, status=result.status,
            duration_ms=result.duration_ms,
        )
        return result

    @abstractmethod
    def execute(self, task: AgentTask) -> AgentResult:
        """Perform the agent's unit of work."""
        raise NotImplementedError

    # -- helpers for subclasses -------------------------------------------
    def _session(self):
        if self.session_factory is None:
            raise RuntimeError("Agent has no session_factory; database access unavailable")
        return self.session_factory.create()

    def _project_dir(self, project_id: int, *parts: str):
        from pathlib import Path

        root = Path(self.config.resolved_data_dir()) / "projects" / str(project_id)
        path = root.joinpath(*parts) if parts else root
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _require_memory(self, mb: int) -> None:
        """Fail gracefully when memory is insufficient (section G)."""
        self.resource_monitor.require_memory(mb)
