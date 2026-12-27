"""Request/response schemas for the HTTP API (Pydantic v2)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


# --- Projects ---------------------------------------------------------------
class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    topic: str = Field(default="", max_length=512)
    description: str = Field(default="", max_length=2000)
    video_type: Literal["long_form", "short_form"] = "long_form"
    target_resolution: Literal["720p", "480p"] = "720p"
    settings: dict[str, Any] = Field(default_factory=dict)


class ProjectOut(BaseModel):
    id: int
    name: str
    slug: str
    description: str
    topic: str
    video_type: str
    target_resolution: str
    status: str
    created_at: str | None = None
    updated_at: str | None = None


# --- Pipeline ---------------------------------------------------------------
class PipelineInputs(BaseModel):
    topic: str = Field(default="", max_length=512)
    urls: list[str] = Field(default_factory=list, max_length=10)
    sources: list[dict[str, Any]] = Field(default_factory=list, max_length=10)
    youtube_query: str = Field(default="", max_length=512)
    word_count: int = Field(default=700, ge=50, le=20000)
    target_scenes: int = Field(default=8, ge=1, le=60)
    tone: str = Field(default="informative", max_length=64)
    language: str = Field(default="en", max_length=16)
    resolution: Literal["720p", "480p"] = "720p"
    title: str = Field(default="", max_length=512)
    voice: str = Field(default="piper:en_US-lessac-medium", max_length=128)
    media_dir: str | None = Field(default=None, max_length=1024)
    download_commons: bool = False
    max_results: int = Field(default=8, ge=1, le=25)
    # Per-run override for cloud LLM fallback. None/absent → project settings
    # (settings.llm_cloud_opt_in) decide; explicit true/false wins for this run.
    llm_cloud_opt_in: bool | None = None

    @field_validator("urls")
    @classmethod
    def _validate_urls(cls, value: list[str]) -> list[str]:
        for url in value:
            cleaned = url.strip()
            if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
                raise ValueError("research URLs must start with http:// or https://")
        return value


class PipelineRunRequest(BaseModel):
    project_id: int | None = None
    project: ProjectCreate | None = None
    inputs: PipelineInputs = Field(default_factory=PipelineInputs)
    background: bool = False

    @field_validator("project_id")
    @classmethod
    def _either(cls, v):
        return v


class AgentRunRequest(BaseModel):
    project_id: int
    instruction: str = Field(default="", max_length=2000)
    inputs: dict[str, Any] = Field(default_factory=dict)


# --- Scripts / scenes ---------------------------------------------------------
class ScriptGenerateRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=512)
    tone: str = Field(default="informative", max_length=64)
    language: str = Field(default="en", max_length=16)
    word_count: int = Field(default=700, ge=50, le=20000)
    research_summary: str = Field(default="", max_length=20000)


class ScriptUpdateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=200_000)
    title: str | None = Field(default=None, max_length=512)


# --- Settings -----------------------------------------------------------------
class SettingUpdate(BaseModel):
    key: str = Field(min_length=1, max_length=255)
    value: dict[str, Any]
    description: str = Field(default="", max_length=1000)


class SkillToggle(BaseModel):
    enabled: bool


# --- Serialisation helpers ---------------------------------------------------
def iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None
