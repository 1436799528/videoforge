"""Research sources and trend signals discovered during pre-production."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Float, String, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from videoforge.db.base import Base, IdMixin, TimestampMixin


class ResearchSource(Base, IdMixin, TimestampMixin):
    __tablename__ = "research_sources"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(512), default="")
    url: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[str] = mapped_column(String(64), default="web")  # web|youtube|book|dataset
    snippet: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text, default="")
    # Copyright safeguard: always recorded (section F).
    licence: Mapped[str] = mapped_column(String(128), default="unknown")
    retrieved_at: Mapped[datetime | None] = mapped_column(nullable=True)
    meta: Mapped[dict] = mapped_column("metadata", JSON, default=dict)

    project: Mapped["Project"] = relationship("Project", back_populates="research_sources")  # noqa: F821


class Trend(Base, IdMixin, TimestampMixin):
    __tablename__ = "trends"

    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    topic: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(64), default="global")
    signal: Mapped[str] = mapped_column(String(64), default="interest")
    score: Mapped[float] = mapped_column(Float, default=0.0)
    observed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    meta: Mapped[dict] = mapped_column("metadata", JSON, default=dict)

    project: Mapped["Project | None"] = relationship("Project", back_populates="trends")  # noqa: F821
