"""Repositories for audit logs and the key/value settings store."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from videoforge.db.models.log import Log, Setting
from videoforge.db.repositories.base import SQLAlchemyRepository


class LogRepository(SQLAlchemyRepository[Log]):
    model = Log  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def add_log(self, *, level: str, logger: str, message: str, project_id: Optional[int] = None, context: Optional[dict] = None) -> Log:
        log = Log(
            level=level,
            logger=logger,
            message=message,
            project_id=project_id,
            context=context or {},
        )
        return self.add(log)

    def list_recent(self, *, project_id: Optional[int] = None, limit: int = 200) -> list[Log]:
        stmt = select(Log).order_by(Log.id.desc()).limit(limit)
        if project_id is not None:
            stmt = stmt.where(Log.project_id == project_id)
        return list(self.session.scalars(stmt))


class SettingRepository(SQLAlchemyRepository[Setting]):
    model = Setting  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def put(self, *, key: str, value: dict, description: str = "") -> Setting:
        existing = self.session.get(Setting, key)
        if existing is None:
            existing = Setting(key=key)
            self.session.add(existing)
        existing.value = value
        if description:
            existing.description = description
        self.session.flush()
        return existing

    def get(self, key: str) -> Optional[Setting]:  # type: ignore[override]
        return self.session.get(Setting, key)

    def get_value(self, key: str, default: Optional[dict] = None) -> Optional[dict]:
        setting = self.session.get(Setting, key)
        return setting.value if setting else default
