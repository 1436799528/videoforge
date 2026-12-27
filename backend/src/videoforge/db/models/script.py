"""Scripts and their scene breakdowns."""

from __future__ import annotations

from sqlalchemy import JSON, Enum as SAEnum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from videoforge.db.base import Base, IdMixin, TimestampMixin

SCRIPT_STATUSES = ("draft", "generated", "approved", "in_production")


class Script(Base, IdMixin, TimestampMixin):
    __tablename__ = "scripts"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(512), default="")
    topic: Mapped[str] = mapped_column(String(512), default="")
    tone: Mapped[str] = mapped_column(String(64), default="informative")
    language: Mapped[str] = mapped_column(String(16), default="en")
    content: Mapped[str] = mapped_column(Text, default="")
    outline: Mapped[list] = mapped_column(JSON, default=list)  # list of section dicts
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(
        SAEnum(*SCRIPT_STATUSES, name="script_status"), default="draft"
    )
    model_used: Mapped[str] = mapped_column(String(128), default="")

    project: Mapped["Project"] = relationship("Project", back_populates="scripts")  # noqa: F821
    scenes: Mapped[list["Scene"]] = relationship(  # noqa: F821
        "Scene", back_populates="script", cascade="all, delete-orphan", order_by="Scene.index"
    )
    voiceovers: Mapped[list["Voiceover"]] = relationship(  # noqa: F821
        "Voiceover", back_populates="script"
    )


SCENE_STATUSES = ("planned", "narrated", "shot", "edited", "approved")


class Scene(Base, IdMixin, TimestampMixin):
    __tablename__ = "scenes"

    script_id: Mapped[int] = mapped_column(ForeignKey("scripts.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(512), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    narration: Mapped[str] = mapped_column(Text, default="")
    visual_notes: Mapped[str] = mapped_column(Text, default="")
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    media_refs: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(
        SAEnum(*SCENE_STATUSES, name="scene_status"), default="planned"
    )

    script: Mapped["Script"] = relationship("Script", back_populates="scenes")  # noqa: F821
    # One-directional relationship; Project is reached through the script as well.
    project: Mapped["Project"] = relationship("Project")  # noqa: F821
