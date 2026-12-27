"""Repositories for research sources and trend signals."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from videoforge.db.models.research import ResearchSource, Trend
from videoforge.db.repositories.base import SQLAlchemyRepository


class ResearchRepository(SQLAlchemyRepository[ResearchSource]):
    model = ResearchSource  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def add_source(
        self,
        *,
        project_id: int,
        title: str = "",
        url: str = "",
        source_type: str = "web",
        snippet: str = "",
        content: str = "",
        licence: str = "unknown",
        metadata: Optional[dict] = None,
    ) -> ResearchSource:
        src = ResearchSource(
            project_id=project_id,
            title=title,
            url=url,
            source_type=source_type,
            snippet=snippet,
            content=content,
            licence=licence,
            retrieved_at=datetime.utcnow(),
            meta=metadata or {},
        )
        return self.add(src)

    def list_by_project(self, project_id: int, *, limit: int = 100) -> list[ResearchSource]:
        stmt = (
            select(ResearchSource)
            .where(ResearchSource.project_id == project_id)
            .order_by(ResearchSource.id.desc())
            .limit(limit)
        )
        return list(self.session.scalars(stmt))

    def add_trend(
        self,
        *,
        topic: str,
        project_id: Optional[int] = None,
        platform: str = "global",
        signal: str = "interest",
        score: float = 0.0,
        metadata: Optional[dict] = None,
    ) -> Trend:
        trend = Trend(
            topic=topic,
            project_id=project_id,
            platform=platform,
            signal=signal,
            score=score,
            observed_at=datetime.utcnow(),
            meta=metadata or {},
        )
        return self.add(trend)

    def top_trends(self, *, project_id: Optional[int] = None, limit: int = 20) -> list[Trend]:
        stmt = select(Trend).order_by(Trend.score.desc()).limit(limit)
        if project_id is not None:
            stmt = stmt.where(Trend.project_id == project_id)
        return list(self.session.scalars(stmt))
