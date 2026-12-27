"""Repositories for the agent catalogue and the skill registry (persisted)."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from videoforge.db.models.agent import Agent
from videoforge.db.models.skill import Skill
from videoforge.db.repositories.base import SQLAlchemyRepository


class AgentCatalogueRepository(SQLAlchemyRepository[Agent]):
    model = Agent  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def upsert(
        self,
        *,
        name: str,
        agent_class: str,
        display_name: str = "",
        description: str = "",
        stage: str = "general",
        enabled: bool = True,
        max_steps: int = 10,
        config: Optional[dict] = None,
    ) -> Agent:
        existing = self.session.scalar(select(Agent).where(Agent.name == name))
        if existing is None:
            existing = Agent(name=name)
            self.session.add(existing)
        existing.display_name = display_name or name
        existing.description = description
        existing.agent_class = agent_class
        existing.stage = stage
        existing.enabled = enabled
        existing.max_steps = max_steps
        existing.config = config or {}
        self.session.flush()
        return existing

    def list_enabled(self) -> list[Agent]:
        stmt = select(Agent).where(Agent.enabled.is_(True)).order_by(Agent.id)
        return list(self.session.scalars(stmt))


class SkillCatalogueRepository(SQLAlchemyRepository[Skill]):
    model = Skill  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def upsert(
        self,
        *,
        skill_id: str,
        name: str,
        skill_type: str = "python",
        description: str = "",
        enabled: bool = True,
        version: str = "0.1.0",
        permissions: Optional[list[str]] = None,
        execution_policy: str = "allowlisted",
        config: Optional[dict] = None,
        entrypoint: str = "",
    ) -> Skill:
        existing = self.session.scalar(select(Skill).where(Skill.skill_id == skill_id))
        if existing is None:
            existing = Skill(skill_id=skill_id)
            self.session.add(existing)
        existing.name = name
        existing.skill_type = skill_type
        existing.description = description
        existing.enabled = enabled
        existing.version = version
        existing.permissions = permissions or []
        existing.execution_policy = execution_policy
        existing.config = config or {}
        existing.entrypoint = entrypoint
        self.session.flush()
        return existing

    def set_enabled(self, skill_id: str, enabled: bool) -> Optional[Skill]:
        skill = self.session.scalar(select(Skill).where(Skill.skill_id == skill_id))
        if skill is None:
            return None
        skill.enabled = enabled
        self.session.flush()
        return skill
