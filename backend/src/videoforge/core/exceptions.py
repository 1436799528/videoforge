"""Application-wide exception hierarchy.

Every module raises only subclasses of :class:`VideoForgeError`. This makes
error handling and recovery (section A) uniform across the platform and lets
the API translate failures into structured HTTP responses.
"""

from __future__ import annotations

from typing import Any, Optional


class VideoForgeError(Exception):
    """Base class for all expected application errors."""

    code: str = "internal_error"
    http_status: int = 500

    def __init__(
        self,
        message: str,
        *,
        details: Optional[dict[str, Any]] = None,
        cause: Optional[Exception] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        self.cause = cause

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }


class ConfigurationError(VideoForgeError):
    code = "configuration_error"
    http_status = 500


class ValidationError(VideoForgeError):
    code = "validation_error"
    http_status = 422


class DatabaseError(VideoForgeError):
    code = "database_error"
    http_status = 500


class NotFoundError(VideoForgeError):
    code = "not_found"
    http_status = 404


class SkillError(VideoForgeError):
    code = "skill_error"
    http_status = 500


class ToolPermissionError(SkillError):
    code = "tool_permission_denied"
    http_status = 403


class AgentError(VideoForgeError):
    code = "agent_error"
    http_status = 500


class ResourceExhaustedError(VideoForgeError):
    code = "resource_exhausted"
    http_status = 507


class MediaProcessingError(VideoForgeError):
    code = "media_processing_error"
    http_status = 422


class ExternalServiceError(VideoForgeError):
    code = "external_service_error"
    http_status = 502


class CheckpointError(VideoForgeError):
    code = "checkpoint_error"
    http_status = 500
