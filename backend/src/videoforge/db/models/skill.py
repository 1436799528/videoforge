"""Skill registry persistence.

Skills are independently installable, configurable, and can be enabled or
disabled at runtime (section D). This entity mirrors the in-memory registry
so that configuration survives restarts.
"""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from videoforge.db.base import Base, IdMixin, TimestampMixin


class Skill(Base, IdMixin, TimestampMixin):
    __tablename__ = "skills"

    skill_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    skill_type: Mapped[str] = mapped_column(String(32), default="python")  # python|ffmpeg|mcp|external
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[str] = mapped_column(String(32), default="0.1.0")
    # Permissions the skill is allowed to request (tool identifiers).
    permissions: Mapped[list[str]] = mapped_column(JSON, default=list)
    execution_policy: Mapped[str] = mapped_column(String(32), default="allowlisted")
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    entrypoint: Mapped[str] = mapped_column(String(255), default="")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Skill skill_id={self.skill_id!r} enabled={self.enabled}>"
