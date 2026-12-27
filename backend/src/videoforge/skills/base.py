"""Base contract for VIDEOFORGE skills.

A *skill* is an independently installable, configurable unit of capability
(section D). Skills declare the permissions (tool identifiers) they require;
the registry enforces a permission policy before every invocation. Skills
return a typed :class:`SkillResult` instead of raising for expected failures,
and may raise :class:`~videoforge.core.exceptions.SkillError` only for truly
unrecoverable conditions.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SkillContext:
    """Everything a skill needs at invocation time.

    Constructed by the registry; skills must treat it as read-only.
    """

    config: Any  # videoforge.core.config.AppConfig
    work_dir: Path
    # Collaborators; may be None in lightweight/test contexts.
    resource_monitor: Any = None
    session_factory: Any = None
    logger: Any = None


@dataclass
class SkillResult:
    """Typed outcome of a skill invocation."""

    success: bool
    output: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)  # paths of created files
    error: str | None = None
    duration_ms: int = 0
    skill_id: str = ""

    @classmethod
    def ok(cls, *, output: dict[str, Any] | None = None, artifacts: list[str] | None = None,
           duration_ms: int = 0, skill_id: str = "") -> "SkillResult":
        return cls(success=True, output=output or {}, artifacts=artifacts or [],
                   duration_ms=duration_ms, skill_id=skill_id)

    @classmethod
    def failed(cls, *, error: str, output: dict[str, Any] | None = None,
               duration_ms: int = 0, skill_id: str = "") -> "SkillResult":
        return cls(success=False, output=output or {}, artifacts=[], error=error,
                   duration_ms=duration_ms, skill_id=skill_id)


class Skill(ABC):
    """Abstract base class every skill implements."""

    #: Stable identifier, e.g. ``ffmpeg.probe``.
    skill_id: str = "abstract"
    #: Human-readable name.
    name: str = "abstract"
    #: One-line description used by the marketplace UI.
    description: str = ""
    #: Category used by the marketplace UI.
    skill_type: str = "python"  # python | ffmpeg | mcp | external
    #: Tool identifiers the skill is allowed to use (section D policy).
    permissions: list[str] = []
    #: Optional version string.
    version: str = "0.1.0"

    # ------------------------------------------------------------------
    @abstractmethod
    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        """Run the skill. Implementations must validate their payload."""
        raise NotImplementedError

    def describe(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "description": self.description,
            "skill_type": self.skill_type,
            "permissions": list(self.permissions),
            "version": self.version,
        }

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Skill {self.skill_id} v{self.version}>"
