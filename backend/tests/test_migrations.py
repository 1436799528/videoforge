"""Integration test: Alembic migrations execute successfully.

Runs the real ``alembic`` CLI against a scratch SQLite file, verifying
``upgrade head`` then ``downgrade base`` then ``upgrade head``. Skipped only
if alembic is unavailable.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

alembic = pytest.importorskip("alembic")

BACKEND = Path(__file__).resolve().parents[1]


def _run_alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["VIDEOFORGE_DATABASE_URL"] = f"sqlite:///{db_path}"
    env["PYTHONPATH"] = "src"
    return subprocess.run(
        ["alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_migration_cycle(tmp_path):
    db_path = tmp_path / "migration_check.db"

    up = _run_alembic(db_path, "upgrade", "head")
    assert up.returncode == 0, f"upgrade failed:\n{up.stdout}\n{up.stderr}"

    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    finally:
        conn.close()
    for expected in ("projects", "agents", "skills", "scripts", "scenes", "exports"):
        assert expected in tables, f"missing table after upgrade: {expected}"

    down = _run_alembic(db_path, "downgrade", "base")
    assert down.returncode == 0, f"downgrade failed:\n{down.stdout}\n{down.stderr}"

    up2 = _run_alembic(db_path, "upgrade", "head")
    assert up2.returncode == 0, f"re-upgrade failed:\n{up2.stdout}\n{up2.stderr}"
