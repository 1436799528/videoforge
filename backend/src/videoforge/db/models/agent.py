"""Catalogue of autonomous agents known to the orchestrator."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from videoforge.db.base import Base, IdMixin, TimestampMixin


class Agent(Base, IdMixin, TimestampMixin):
    __tablename__ = "agents"

    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(255), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    agent_class: Mapped[str] = mapped_column(String(255), nullable=False)
    # Stage in the production pipeline this agent belongs to.
    stage: Mapped[str] = mapped_column(String(64), default="general")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    max_steps: Mapped[int] = mapped_column(Integer, default=10)
    config: Mapped[dict] = mapped_column(JSON, default=dict)

    production_tasks: Mapped[list["ProductionTask"]] = relationship(  # noqa: F821
        "ProductionTask", back_populates="agent_ref"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Agent name={self.name!r} enabled={self.enabled}>"
