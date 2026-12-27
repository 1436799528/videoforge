"""Shared pytest fixtures."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from videoforge.core.config import AppConfig, reset_config, set_config
from videoforge.db.base import Base
import videoforge.db.models  # noqa: F401  (register metadata)


@pytest.fixture()
def test_config() -> AppConfig:
    """An isolated in-memory configuration for a test."""
    cfg = AppConfig(database_url="sqlite:///:memory:", environment="test", max_memory_mb=256)
    set_config(cfg)
    yield cfg
    reset_config()


@pytest.fixture()
def db_session(test_config):
    """A SQLAlchemy session bound to a fresh in-memory SQLite database."""
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    session = maker()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
