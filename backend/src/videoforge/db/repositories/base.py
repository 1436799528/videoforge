"""Generic repository pattern over SQLAlchemy sessions.

Repositories isolate business logic from ORM details and provide the single
place where query construction lives. Every entity gets a thin, typed
repository so the rest of the application never writes raw queries.
"""

from __future__ import annotations

from typing import Any, Generic, Optional, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from videoforge.db.base import Base

T = TypeVar("T", bound=Base)


class SQLAlchemyRepository(Generic[T]):
    """CRUD base for a single entity type."""

    model: type[T]

    def __init__(self, session: Session) -> None:
        self.session = session

    # --- Lifecycle ---------------------------------------------------------
    def add(self, obj: T) -> T:
        self.session.add(obj)
        self.session.flush()
        return obj

    def get(self, obj_id: int) -> Optional[T]:
        return self.session.get(self.model, obj_id)

    def get_or_none(self, obj_id: int) -> Optional[T]:
        return self.session.get(self.model, obj_id)

    def list(self, *, limit: int = 100, offset: int = 0) -> list[T]:
        stmt = select(self.model).order_by(self.model.id.desc()).limit(limit).offset(offset)
        return list(self.session.scalars(stmt))

    def count(self) -> int:
        stmt = select(func.count()).select_from(self.model)
        return int(self.session.scalar(stmt) or 0)

    def update(self, obj: T) -> T:
        self.session.flush()
        self.session.refresh(obj)
        return obj

    def delete(self, obj: T) -> None:
        self.session.delete(obj)
        self.session.flush()

    def flush(self) -> None:
        self.session.flush()
