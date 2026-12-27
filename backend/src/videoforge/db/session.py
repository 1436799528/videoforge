"""Database engine and session management.

The connection URL is abstracted (SQLite by default, PostgreSQL-ready) so the
persistence backend can change without touching application code. Sessions are
created per unit-of-work via :class:`SessionFactory`.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import DatabaseError
from videoforge.core.logging import get_logger

logger = get_logger(__name__)


class SessionFactory:
    """Creates scoped database sessions for the configured engine."""

    def __init__(self, engine: Engine, make_session: sessionmaker[Session]) -> None:
        self._engine = engine
        self._make_session = make_session

    @classmethod
    def from_config(cls, config: AppConfig) -> "SessionFactory":
        url = config.database_url
        connect_args: dict = {}
        if url.startswith("sqlite"):
            # Allow use across threads (FastAPI/background workers).
            connect_args = {"check_same_thread": False}
        try:
            engine = create_engine(
                url,
                echo=config.db_echo,
                future=True,
                pool_pre_ping=True,
                connect_args=connect_args,
            )
        except Exception as exc:  # pragma: no cover - defensive
            raise DatabaseError("Failed to create database engine", details={"url": url}) from exc
        maker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
        return cls(engine, maker)

    @property
    def engine(self) -> Engine:
        return self._engine

    def create(self) -> Session:
        return self._make_session()

    def dispose(self) -> None:
        self._engine.dispose()


@contextmanager
def get_session(factory: SessionFactory | None = None) -> Iterator[Session]:
    """Yield a transactional session, committing on success and rolling back
    on error. Use as a context manager."""
    if factory is None:
        # Late import to avoid a circular reference at module import time.
        from videoforge.core.di import get_config  # noqa: F401
        # Callers that rely on the default factory should pass one explicitly;
        # this branch supports quick scripts only.
        raise DatabaseError("get_session requires an explicit SessionFactory")
    session = factory.create()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def create_all(factory: SessionFactory) -> None:
    """Create all tables (used by tests and first-run bootstrap)."""
    from videoforge.db.base import Base as _Base

    _Base.metadata.create_all(factory.engine)
    logger.info("database schema initialised", url=str(factory.engine.url))


def init_db(config: AppConfig) -> SessionFactory:
    """Convenience helper: build a factory and create the schema."""
    factory = SessionFactory.from_config(config)
    create_all(factory)
    return factory


def drop_all(factory: SessionFactory) -> None:
    from videoforge.db.base import Base as _Base

    _Base.metadata.drop_all(factory.engine)
