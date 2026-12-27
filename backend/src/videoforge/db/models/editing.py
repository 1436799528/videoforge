"""Editing jobs, fine-grained production tasks, and exports."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Enum as SAEnum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from videoforge.db.base import Base, IdMixin, TimestampMixin

JOB_STATUSES = ("queued", "running", "paused", "success", "failed", "cancelled")
TASK_STATUSES = ("pending", "running", "success", "failed", "retrying", "skipped")
EXPORT_STATUSES = ("queued", "running", "success", "failed")


class EditingJob(Base, IdMixin, TimestampMixin):
    __tablename__ = "editing_jobs"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(512), default="")
    status: Mapped[str] = mapped_column(SAEnum(*JOB_STATUSES, name="job_status"), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)  # 0..100
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    # Serialised checkpoint so an interrupted job can resume (section J).
    checkpoint: Mapped[dict] = mapped_column(JSON, default=dict)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)

    project: Mapped["Project"] = relationship("Project", back_populates="editing_jobs")  # noqa: F821
    tasks: Mapped[list["ProductionTask"]] = relationship(  # noqa: F821
        "ProductionTask", back_populates="editing_job", cascade="all, delete-orphan"
    )


class ProductionTask(Base, IdMixin, TimestampMixin):
    __tablename__ = "production_tasks"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    editing_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("editing_jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Optional link to the agents catalogue; agent_name is the runtime handle.
    agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    agent_name: Mapped[str] = mapped_column(String(128), default="")
    skill_name: Mapped[str] = mapped_column(String(128), default="")
    task_type: Mapped[str] = mapped_column(String(64), default="generic")
    status: Mapped[str] = mapped_column(SAEnum(*TASK_STATUSES, name="task_status"), default="pending")
    input_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    output_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    error: Mapped[str] = mapped_column(Text, default="")
    scheduled_at: Mapped[datetime | None] = mapped_column(nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    # Partial progress saved so the task can resume (section J).
    checkpoint: Mapped[dict] = mapped_column(JSON, default=dict)
    depends_on: Mapped[list] = mapped_column(JSON, default=list)  # list of task ids

    editing_job: Mapped["EditingJob | None"] = relationship("EditingJob", back_populates="tasks")  # noqa: F821
    agent_ref: Mapped["Agent | None"] = relationship("Agent", back_populates="production_tasks")  # noqa: F821


class Export(Base, IdMixin, TimestampMixin):
    __tablename__ = "exports"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    editing_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("editing_jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    file_path: Mapped[str] = mapped_column(Text, default="")
    format: Mapped[str] = mapped_column(String(16), default="mp4")
    resolution: Mapped[str] = mapped_column(String(16), default="720p")
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    checksum: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(SAEnum(*EXPORT_STATUSES, name="export_status"), default="queued")

    project: Mapped["Project"] = relationship("Project", back_populates="exports")  # noqa: F821
