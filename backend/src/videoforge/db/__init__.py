"""Database package.

Importing :mod:`videoforge.db` registers all ORM models. The session factory
in :mod:`videoforge.db.session` is the only sanctioned way to obtain a
database connection; repositories build on top of it.
"""

from videoforge.db import models  # noqa: F401  (registers metadata)
from videoforge.db.base import Base
from videoforge.db.session import SessionFactory, get_session

__all__ = ["Base", "SessionFactory", "get_session", "models"]
