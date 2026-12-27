"""Automatic project folder initialisation (spec section 2).

Every VIDEOFORGE project gets a durable, organised on-disk layout rooted at
``<data_dir>/projects/<project_id>/``::

    project/
        references/   videos/  audio/  images/  frames/  scenes/
        animations/   style/   scripts/  assets/  subtitles/
        exports/      logs/

Race-safe, idempotent, and it never deletes anything. A ``project.config.json``
manifest is written at the root recording the layout version, project id and
the asset-licence ledger pointer. External assets downloaded later append to
``assets/licence_ledger.jsonl`` (see the media agents).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_LAYOUT_VERSION = 1
PROJECT_SUBDIRS = (
    "references", "videos", "audio", "images", "frames", "scenes",
    "animations", "style", "scripts", "assets", "subtitles",
    "exports", "logs",
)


def project_root(data_dir: Path, project_id: int) -> Path:
    return Path(data_dir).expanduser().resolve() / "projects" / str(project_id)


def write_manifest(root: Path, project_id: int, *, name: str = "",
                   topic: str = "", settings: dict[str, Any] | None = None) -> Path:
    manifest = {
        "layout_version": PROJECT_LAYOUT_VERSION,
        "project_id": project_id,
        "name": name,
        "topic": topic,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "settings": dict(settings or {}),
        "assets_ledger": "assets/licence_ledger.jsonl",
        "subtitles_dir": "subtitles",
        "exports_dir": "exports",
    }
    path = root / "project.config.json"
    if not path.exists():
        path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    else:  # merge, preserving original creation metadata
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
            existing.setdefault("layout_version", PROJECT_LAYOUT_VERSION)
            existing["name"] = name or existing.get("name", "")
            existing["topic"] = topic or existing.get("topic", "")
            path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
        except (ValueError, OSError):
            path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


def ensure_project_layout(data_dir: Path, project_id: int, *, name: str = "",
                          topic: str = "",
                          settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create the full project tree + manifest. Idempotent; never deletes."""
    root = project_root(data_dir, project_id)
    created: list[str] = []
    for subdir in PROJECT_SUBDIRS:
        target = root / subdir
        if not target.exists():
            target.mkdir(parents=True, exist_ok=True)
            created.append(subdir)
    (root / "logs").mkdir(parents=True, exist_ok=True)
    manifest = write_manifest(root, project_id, name=name, topic=topic, settings=settings)
    ledger = root / "assets" / "licence_ledger.jsonl"
    if not ledger.exists():
        ledger.touch()
    return {
        "project_id": project_id,
        "root": str(root),
        "created": created,
        "manifest": str(manifest),
        "subdirs": list(PROJECT_SUBDIRS),
    }


def append_licence_entry(data_dir: Path, project_id: int, entry: dict[str, Any]) -> None:
    """Record provenance/licence of an asset. Every external asset must call this."""
    ledger = project_root(data_dir, project_id) / "assets" / "licence_ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **entry}, default=str)
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
