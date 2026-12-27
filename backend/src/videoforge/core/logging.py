"""Structured, level-aware logging.

The platform emits JSON-structured log records in production and human
readable records in development. The formatter never serialises secrets: any
value whose key looks sensitive is masked before emission (section J).
"""

from __future__ import annotations

import json
import logging
import sys
import time
from typing import Any

_SENSITIVE_KEYS = {
    "password", "token", "secret", "api_key", "apikey", "auth",
    "authorization", "credential", "private_key", "access_key", "session",
}
_RESERVED = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys())


def _is_sensitive(key: str) -> bool:
    lower = key.lower()
    return any(seg in lower for seg in _SENSITIVE_KEYS)


class JsonFormatter(logging.Formatter):
    """Render log records as single-line JSON with custom ``extra`` fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "module": record.module,
            "line": record.lineno,
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        for key, value in record.__dict__.items():
            if key in _RESERVED or key.startswith("_"):
                continue
            payload[key] = "***" if _is_sensitive(key) else value
        return json.dumps(payload, default=str)


class TextFormatter(logging.Formatter):
    """Human readable formatter used in development."""

    def __init__(self) -> None:
        super().__init__(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%H:%M:%S",
        )

    def format(self, record: logging.LogRecord) -> str:
        for key in list(record.__dict__.keys()):
            if key in _RESERVED or key.startswith("_"):
                continue
            if _is_sensitive(key):
                setattr(record, key, "***")
        return super().format(record)


_configured = False


class _StructuredAdapter(logging.LoggerAdapter):
    """Lets call sites pass structured fields as keyword arguments.

    ``logger.info("msg", user="x", duration_ms=12)`` is recorded as ``extra``
    fields and rendered by the JSON formatter (sensitive keys are masked
    there). Keys that collide with the reserved LogRecord attribute namespace
    are dropped to avoid ``KeyError`` at record creation time.
    """

    def process(self, msg, kwargs):
        extra = dict(kwargs.pop("extra", None) or {})
        for key in list(kwargs):
            if key in _RESERVED or key.startswith("_"):
                continue
            extra[key] = kwargs.pop(key)
        kwargs["extra"] = extra
        return msg, kwargs

    def exception(self, msg, *args, **kwargs):  # noqa: D401 - convenience
        kwargs.setdefault("exc_info", True)
        msg, kwargs = self.process(msg, kwargs)
        return self.logger.exception(msg, *args, **kwargs)


def configure_logging(level: str = "INFO", fmt: str = "json") -> None:
    """Configure the root logger exactly once per process."""
    global _configured
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if fmt == "json" else TextFormatter())

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    # Remove any previously attached handlers to avoid duplicate lines.
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    _configured = True


def get_logger(name: str) -> logging.LoggerAdapter:
    """Return a structured logger, configuring the stack on first use."""
    if not _configured:
        configure_logging()
    return _StructuredAdapter(logging.getLogger(name), {})
