"""Project entity - the top-level workspace for a video production."""

from __future__ import annotations

from sqlalchemy import JSON, Enum as SAEnum
from sqlalchemy import Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from videoforge.db.base import Base, IdMixin, TimestampMixin

VIDEO_TYPES = ("long_form", "short_form")
PROJECT_STATUSES = ("draft", "researching", "scripting", "production", "editing", "exporting", "completed", "failed")


class Project(Base, IdMixin, TimestampMixin):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    topic: Mapped[str] = mapped_column(String(512), default="")
    video_type: Mapped[str] = mapped_column(SAEnum(*VIDEO_TYPES, name="video_type"), default="long_form")
    target_resolution: Mapped[str] = mapped_column(String(16), default="720p")
    status: Mapped[str] = mapped_column(SAEnum(*PROJECT_STATUSES, name="project_status"), default="draft")
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # JSON-encoded

    scripts: Mapped[list["Script"]] = relationship(  # noqa: F821
        "Script", back_populates="project", cascade="all, delete-orphan"
    )
    research_sources: Mapped[list["ResearchSource"]] = relationship(  # noqa: F821
        "ResearchSource", back_populates="project", cascade="all, delete-orphan"
    )
    trends: Mapped[list["Trend"]] = relationship(  # noqa: F821
        "Trend", back_populates="project", cascade="all, delete-orphan"
    )
    media_assets: Mapped[list["MediaAsset"]] = relationship(  # noqa: F821
        "MediaAsset", back_populates="project", cascade="all, delete-orphan"
    )
    transcripts: Mapped[list["Transcript"]] = relationship(  # noqa: F821
        "Transcript", back_populates="project", cascade="all, delete-orphan"
    )
    voiceovers: Mapped[list["Voiceover"]] = relationship(  # noqa: F821
        "Voiceover", back_populates="project", cascade="all, delete-orphan"
    )
    editing_jobs: Mapped[list["EditingJob"]] = relationship(  # noqa: F821
        "EditingJob", back_populates="project", cascade="all, delete-orphan"
    )
    exports: Mapped[list["Export"]] = relationship(  # noqa: F821
        "Export", back_populates="project", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Project id={self.id} slug={self.slug!r} status={self.status!r}>"
