"""Security primitives: safe paths, subprocess argument building, secret masking.

These helpers enforce the "Secure subprocess execution", "Safe file handling"
and "Never expose credentials" requirements (sections A, J). They are pure
functions and are covered by the test-suite.
"""

from __future__ import annotations

import os
import re
import shlex
from pathlib import Path
from typing import Iterable, Sequence

from videoforge.core.exceptions import ValidationError

_SENSITIVE_RE = re.compile(
    r"(?i)(password|passwd|token|secret|api[_-]?key|access[_-]?key|"
    r"authorization|private[_-]?key|credential|session[_-]?id)"
)
# Value-shaped secrets that may appear without a key name (e.g. echoed headers).
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}")
_GOOGLE_KEY_RE = re.compile(r"(?i)(x-goog-api-key[\'\"]?\s*[:=]\s*[\'\"]?)[A-Za-z0-9._\-]{8,}")
_GROQLIKE_KEY_RE = re.compile(r"\b(sk|gsk|g-or-v1)[-_][A-Za-z0-9_\-]{12,}\b")


def secure_path(base_dir: str | os.PathLike[str], relative: str | os.PathLike[str]) -> Path:
    """Resolve *relative* against *base_dir* and ensure it stays inside it.

    Prevents path-traversal (``../``) escapes. Raises
    :class:`~videoforge.core.exceptions.ValidationError` if the resolved path
    would leave the base directory.
    """
    base = Path(base_dir).expanduser().resolve()
    candidate = (base / Path(relative)).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:  # pragma: no cover - defensive
        raise ValidationError(
            "Path escapes the allowed base directory",
            details={"base": str(base), "candidate": str(candidate)},
        ) from exc
    return candidate


def is_within(base_dir: str | os.PathLike[str], candidate: str | os.PathLike[str]) -> bool:
    """Return ``True`` if *candidate* is inside *base_dir* (no traversal)."""
    try:
        secure_path(base_dir, candidate)
        return True
    except ValidationError:
        return False


def build_command(args: Sequence[str]) -> list[str]:
    """Normalise a command into a list of arguments (no shell, no injection).

    The subprocess execution layer must call tools with an *argument list*,
    never a shell string, so untrusted values cannot be interpreted as shell
    metacharacters.
    """
    return [str(arg) for arg in args if arg is not None]


def quote_command(args: Sequence[str]) -> str:
    """Return a human readable, shell-quoted representation (logging only)."""
    return " ".join(shlex.quote(str(arg)) for arg in args)


def mask_secret(value: str | None, *, visible: int = 4) -> str:
    """Mask all but the first *visible* characters of a secret for logging."""
    if not value:
        return ""
    if len(value) <= visible:
        return "*" * len(value)
    return value[:visible] + "*" * (len(value) - visible)


def redact(text: str) -> str:
    """Redact values that look like secrets inside free-form *text*."""
    text = _SENSITIVE_RE.sub(lambda m: f"{m.group(0)}=***", text)
    text = _BEARER_RE.sub(lambda m: m.group(1) + "***", text)
    text = _GOOGLE_KEY_RE.sub(lambda m: m.group(1) + "***", text)
    text = _GROQLIKE_KEY_RE.sub("***", text)
    return text


def validate_file_extension(path: str | os.PathLike[str], allowed: Iterable[str]) -> bool:
    """Return ``True`` if *path*'s extension is in the *allowed* set."""
    ext = Path(path).suffix.lower()
    return ext in {a.lower() for a in allowed}
