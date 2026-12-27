"""Project repository."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from videoforge.core.validation import slugify, validate_non_empty
from videoforge.db.base import Base
from videoforge.db.models.project import Project
from videoforge.db.repositories.base import SQLAlchemyRepository


class ProjectRepository(SQLAlchemyRepository[Project]):
    model = Project  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create_project(
        self,
        *,
        name: str,
        slug: Optional[str] = None,
        description: str = "",
        topic: str = "",
        video_type: str = "long_form",
        target_resolution: str = "720p",
        settings: Optional[dict] = None,
    ) -> Project:
        name = validate_non_empty(name, field="name")
        final_slug = slug or slugify(name)
        project = Project(
            name=name,
            slug=final_slug,
            description=description,
            topic=topic,
            video_type=video_type,
            target_resolution=target_resolution,
            settings=settings or {},
            status="draft",
        )
        return self.add(project)

    def get_by_slug(self, slug: str) -> Optional[Project]:
        stmt = select(Project).where(Project.slug == slug)
        return self.session.scalar(stmt)

    def set_status(self, project: Project, status: str) -> Project:
        project.status = status
        return self.update(project)
