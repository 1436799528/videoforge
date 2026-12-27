"""Repositories for editing jobs, production tasks and exports."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from videoforge.db.models.editing import EditingJob, Export, ProductionTask
from videoforge.db.repositories.base import SQLAlchemyRepository


class EditingJobRepository(SQLAlchemyRepository[EditingJob]):
    model = EditingJob  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create_job(self, *, project_id: int, name: str = "", settings: Optional[dict] = None) -> EditingJob:
        job = EditingJob(
            project_id=project_id,
            name=name or f"Job {datetime.utcnow().isoformat(timespec='seconds')}",
            status="queued",
            progress=0.0,
            checkpoint={},
            settings=settings or {},
        )
        return self.add(job)

    def get_with_tasks(self, job_id: int) -> Optional[EditingJob]:
        job = self.get(job_id)
        if job is None:
            return None
        _ = job.tasks
        return job

    def save_checkpoint(self, job: EditingJob, checkpoint: dict, *, progress: Optional[float] = None) -> EditingJob:
        job.checkpoint = checkpoint
        if progress is not None:
            job.progress = progress
        return self.update(job)


class ProductionTaskRepository(SQLAlchemyRepository[ProductionTask]):
    model = ProductionTask  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def add_task(
        self,
        *,
        project_id: int,
        agent_name: str,
        task_type: str = "generic",
        skill_name: str = "",
        editing_job_id: Optional[int] = None,
        input_payload: Optional[dict] = None,
        max_attempts: int = 3,
        depends_on: Optional[list] = None,
    ) -> ProductionTask:
        task = ProductionTask(
            project_id=project_id,
            editing_job_id=editing_job_id,
            agent_name=agent_name,
            task_type=task_type,
            skill_name=skill_name,
            status="pending",
            input_payload=input_payload or {},
            max_attempts=max_attempts,
            depends_on=depends_on or [],
        )
        return self.add(task)

    def pending_tasks(self, *, editing_job_id: Optional[int] = None) -> list[ProductionTask]:
        stmt = select(ProductionTask).where(ProductionTask.status == "pending")
        if editing_job_id is not None:
            stmt = stmt.where(ProductionTask.editing_job_id == editing_job_id)
        return list(self.session.scalars(stmt))

    def failed_tasks(self, *, editing_job_id: Optional[int] = None) -> list[ProductionTask]:
        """Tasks eligible for retry / resume (section J)."""
        stmt = select(ProductionTask).where(ProductionTask.status.in_(["failed", "retrying"]))
        if editing_job_id is not None:
            stmt = stmt.where(ProductionTask.editing_job_id == editing_job_id)
        return list(self.session.scalars(stmt))


class ExportRepository(SQLAlchemyRepository[Export]):
    model = Export  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create_export(
        self,
        *,
        project_id: int,
        editing_job_id: Optional[int] = None,
        format: str = "mp4",
        resolution: str = "720p",
    ) -> Export:
        export = Export(
            project_id=project_id,
            editing_job_id=editing_job_id,
            format=format,
            resolution=resolution,
            status="queued",
        )
        return self.add(export)

    def mark_success(self, export: Export, *, file_path: str, file_size_bytes: int, duration_seconds: float, checksum: str) -> Export:
        export.file_path = file_path
        export.file_size_bytes = file_size_bytes
        export.duration_seconds = duration_seconds
        export.checksum = checksum
        export.status = "success"
        return self.update(export)
