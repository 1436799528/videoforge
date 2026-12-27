"""Input/output validation helpers shared across the platform.

These are pure, dependency-free functions used by models, schemas and agents
to guarantee that identifiers, slugs and filenames are safe to persist and to
use in subprocess invocations.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from videoforge.core.exceptions import ValidationError

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_IDENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def slugify(value: str, *, max_length: int = 64) -> str:
    """Convert arbitrary text into a safe lowercase slug."""
    normalised = (
        unicodedata.normalize("NFKD", value)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    normalised = re.sub(r"[^a-z0-9]+", "-", normalised).strip("-")
    normalised = re.sub(r"-{2,}", "-", normalised)
    return normalised[:max_length].strip("-") or "untitled"


def validate_slug(value: str) -> str:
    if not _SLUG_RE.match(value):
        raise ValidationError(
            "Invalid slug; expected lowercase letters, digits and hyphens",
            details={"value": value},
        )
    return value


def sanitize_identifier(value: str) -> str:
    """Return a safe identifier, raising if it cannot be normalised."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", value)
    if not _IDENT_RE.match(cleaned):
        raise ValidationError("Invalid identifier", details={"value": value})
    return cleaned


def safe_filename(value: str, *, max_length: int = 120) -> str:
    """Produce a filesystem-safe filename from arbitrary text."""
    normalised = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    normalised = re.sub(r"[^A-Za-z0-9_.-]", "_", normalised).strip("._")
    if not normalised:
        normalised = "file"
    return normalised[:max_length]


def validate_non_empty(value: str, *, field: str = "value") -> str:
    stripped = (value or "").strip()
    if not stripped:
        raise ValidationError(f"{field} must not be empty", details={"field": field})
    return stripped
