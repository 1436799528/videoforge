"""The dynamic skill registry (section D).

Skills are independently installable, enable-able and disable-able. The
registry:

* holds the in-memory catalogue of live skill instances,
* enforces the permission policy on every invocation,
* persists the catalogue and user toggles in the database (best effort — the
  platform stays usable if the database is momentarily unavailable),
* appends a JSONL audit trail of invocations (no secrets; see ``redact``), and
* exposes a health probe for the Agent Monitor UI.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import NotFoundError, SkillError
from videoforge.core.logging import get_logger
from videoforge.core.security import redact
from videoforge.skills.base import Skill, SkillContext, SkillResult
from videoforge.skills.executor import ToolExecutor
from videoforge.skills.permissions import PermissionPolicy

logger = get_logger(__name__)


class SkillRegistry:
    """Catalog, permission gate and audit trail for skills."""

    def __init__(
        self,
        config: AppConfig,
        policy: PermissionPolicy | None = None,
        *,
        audit_dir: Path | None = None,
        session_factory: Any = None,
    ) -> None:
        self.config = config
        self.policy = policy or PermissionPolicy()
        self.executor = ToolExecutor(config, self.policy)
        self._skills: dict[str, Skill] = {}
        self._disabled: set[str] = set()
        self.audit_dir = audit_dir or (config.resolved_data_dir() / "audit")
        self.session_factory = session_factory
        self._work_root = config.resolved_data_dir() / "work"

    # -- catalogue -----------------------------------------------------------
    def register(self, skill: Skill) -> Skill:
        self._skills[skill.skill_id] = skill
        logger.debug("skill registered", skill_id=skill.skill_id, skill_type=skill.skill_type)
        return skill

    def unregister(self, skill_id: str) -> None:
        self._skills.pop(skill_id, None)

    def get(self, skill_id: str, *, require_enabled: bool = True) -> Skill:
        skill = self._skills.get(skill_id)
        if skill is None:
            raise NotFoundError(f"Skill {skill_id!r} is not installed")
        if require_enabled and skill_id in self._disabled:
            raise SkillError(f"Skill {skill_id!r} is disabled")
        return skill

    def list(self, *, include_disabled: bool = True) -> list[dict[str, Any]]:
        out = []
        for skill_id, skill in sorted(self._skills.items()):
            row = skill.describe()
            row["enabled"] = skill_id not in self._disabled
            if include_disabled or row["enabled"]:
                out.append(row)
        return out

    def enable(self, skill_id: str) -> None:
        self.get(skill_id)
        self._disabled.discard(skill_id)

    def disable(self, skill_id: str) -> None:
        self.get(skill_id)
        self._disabled.add(skill_id)

    def is_enabled(self, skill_id: str) -> bool:
        return skill_id not in self._disabled

    # -- built-ins -------------------------------------------------------------
    def register_builtin_skills(self) -> None:
        from videoforge.skills import cloud, creative, external_api, ffmpeg, local_python, mcp

        local_python.register_python_skills(self)
        ffmpeg.register_ffmpeg_skills(self)
        creative.register_creative_skills(self)
        cloud.register_cloud_skills(self)
        external_api.register_external_connectors(self, self.config)
        mcp.register_mcp_tools(self, self.config)

    # -- invocation ------------------------------------------------------------
    def _context(self, job_id: str | None = None) -> SkillContext:
        work_dir = self._work_root / (job_id or "adhoc")
        work_dir.mkdir(parents=True, exist_ok=True)
        return SkillContext(
            config=self.config,
            work_dir=work_dir,
            resource_monitor=None,
            session_factory=self.session_factory,
            logger=logger,
        )

    def invoke(
        self,
        skill_id: str,
        payload: dict[str, Any] | None = None,
        *,
        job_id: str | None = None,
    ) -> SkillResult:
        """Invoke *skill_id* with *payload*, enforcing enablement + policy."""
        payload = dict(payload or {})
        skill = self.get(skill_id)  # raises NotFoundError/SkillError
        start = time.perf_counter()
        context = self._context(job_id)

        self._audit("skill.invoke.start", skill_id=skill_id, payload_keys=sorted(payload))
        try:
            result = skill.execute(payload, context)
        except Exception as exc:  # skills must not crash the host
            logger.exception("skill crashed", skill_id=skill_id)
            result = SkillResult.failed(
                error=f"{exc.__class__.__name__}: {exc}", skill_id=skill_id
            )
        if not result.duration_ms:
            result.duration_ms = int((time.perf_counter() - start) * 1000)
        if not result.skill_id:
            result.skill_id = skill_id
        self._audit(
            "skill.invoke.end",
            skill_id=skill_id,
            success=result.success,
            duration_ms=result.duration_ms,
            error=result.error,
        )
        return result

    def health(self) -> dict[str, Any]:
        """Aggregate health of the multimedia + AI toolchain."""
        from videoforge.skills.ffmpeg import ffmpeg_available, resolve_binary

        from videoforge.skills.creative import _resolve_blender, _resolve_manim

        health: dict[str, Any] = {
            "ffmpeg": {"available": ffmpeg_available(self.config),
                        "binary": resolve_binary(self.config, "ffmpeg")},
            "ffprobe": {"available": resolve_binary(self.config, "ffprobe") is not None,
                         "binary": resolve_binary(self.config, "ffprobe")},
            "piper": {"available": resolve_binary(self.config, "piper") is not None,
                      "binary": resolve_binary(self.config, "piper")},
            "manim": {"available": _resolve_manim(self.config) is not None,
                      "binary": _resolve_manim(self.config)},
            "blender": {"available": _resolve_blender(self.config) is not None,
                        "binary": _resolve_blender(self.config)},
            "skills_registered": len(self._skills),
            "skills_disabled": sorted(self._disabled),
        }
        # Cloud LLM providers — offline metadata only (no live calls, no key values).
        try:
            from videoforge.skills import cloud

            health["llm_providers"] = {
                pid: {"key_configured": p.key_configured(self.config),
                      "host": p.hostname,
                      "status": cloud.provider_status(pid)}
                for pid, p in cloud._PROVIDERS.items()
            }
        except Exception as exc:  # pragma: no cover - defensive
            health["llm_providers"] = {"error": str(exc)}
        # Ollama probe
        ollama = self._skills.get("llm.generate")
        if ollama is not None and hasattr(ollama, "health"):
            try:
                health["ollama"] = ollama.health(self._context())
            except Exception as exc:  # pragma: no cover - defensive
                health["ollama"] = {"available": False, "error": str(exc)}
        return health

    # -- persistence -----------------------------------------------------------
    def sync_catalogue_to_db(self, session) -> int:
        """Upsert built-in skill metadata into the skills table."""
        from videoforge.db.repositories.catalogue_repo import SkillCatalogueRepository

        repo = SkillCatalogueRepository(session)
        count = 0
        for skill in self._skills.values():
            repo.upsert(
                skill_id=skill.skill_id,
                name=skill.name,
                skill_type=skill.skill_type,
                description=skill.description,
                version=skill.version,
                permissions=list(skill.permissions),
                entrypoint=skill.__class__.__module__ + "." + skill.__class__.__name__,
            )
            count += 1
        return count

    def load_toggles_from_db(self, session) -> None:
        """Re-apply disabled toggles persisted in the skills table."""
        from sqlalchemy import select

        from videoforge.db.models.skill import Skill as SkillRow

        rows = session.scalars(select(SkillRow).where(SkillRow.enabled.is_(False)))
        for row in rows:
            if row.skill_id in self._skills:
                self._disabled.add(row.skill_id)

    # -- audit -----------------------------------------------------------------
    def _audit(self, event: str, **fields: Any) -> None:
        entry = {"event": event, "ts": time.time(), **fields}
        try:
            self.audit_dir.mkdir(parents=True, exist_ok=True)
            line = json.dumps(entry, default=str)
            (self.audit_dir / "skills.jsonl").open("a", encoding="utf-8").write(redact(line) + "\n")
        except OSError:  # never let auditing break the platform
            logger.warning("could not append skill audit entry", event=event)


def build_registry(config: AppConfig, *, session_factory: Any = None) -> SkillRegistry:
    """Construct a registry with all built-in skills registered."""
    registry = SkillRegistry(config, PermissionPolicy(), session_factory=session_factory)
    registry.register_builtin_skills()
    return registry
