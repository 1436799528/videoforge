"""Shared helpers for agents."""

from __future__ import annotations

import hashlib
from pathlib import Path


def sha256_file(path: str | Path) -> str:
    """Compute the SHA-256 of a file without loading it fully into memory."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def words_per_minute_estimate(words: int, target_seconds: float | None = None) -> float:
    """Narrator pace: ~180 wpm for documentaries."""
    if target_seconds and target_seconds > 0:
        return words / target_seconds * 60.0
    return 180.0


def estimate_duration_seconds(words: int) -> float:
    """Estimate narration duration at 180 wpm (+ small pad per sentence)."""
    return round(words / 180.0 * 60.0, 1)


def chunk_text_into_scenes(text: str, target_scenes: int) -> list[str]:
    """Split a script into roughly equal, paragraph-aligned chunks."""
    import re

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paragraphs:
        return []

    # If we have at least one paragraph per scene, distribute paragraphs.
    if len(paragraphs) <= target_scenes:
        return paragraphs

    scenes: list[str] = []
    per_scene = max(1, len(paragraphs) // target_scenes)
    bucket: list[str] = []
    for para in paragraphs:
        bucket.append(para)
        if len(bucket) >= per_scene:
            scenes.append("\n\n".join(bucket))
            bucket = []
    if bucket:
        scenes.append("\n\n".join(bucket))
    return scenes
