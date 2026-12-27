"""Declarative base and shared mixins for the persistence layer.

The data-access layer is intentionally abstracted behind repositories and a
single :class:`Base` so that the SQLite backend used today can be swapped for
PostgreSQL later by changing only the connection URL (section H, B).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Root declarative base for all ORM entities."""


class TimestampMixin:
    """Adds ``created_at`` / ``updated_at`` columns to an entity."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class IdMixin:
    """Integer surrogate primary key used across entities."""

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
