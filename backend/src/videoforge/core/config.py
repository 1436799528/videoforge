"""Centralised, strongly-typed application configuration.

All configuration is loaded from environment variables with the prefix
``VIDEOFORGE_`` and validated at construction time. This satisfies the
"Centralised configuration" and "Secure configuration and secrets
management" requirements (sections A, J).

The configuration object is a process-wide singleton accessed through
:func:`get_config`. Tests may inject an alternative configuration with
:func:`set_config` and restore the default with :func:`reset_config`.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MEDIA_EXTENSIONS = [
    ".mp4", ".mkv", ".mov", ".webm", ".mp3", ".wav", ".ogg", ".flac",
    ".png", ".jpg", ".jpeg", ".svg", ".bmp", ".gif", ".srt", ".vtt",
]


class AppConfig(BaseSettings):
    """Process-wide, validated application configuration."""

    model_config = SettingsConfigDict(
        env_prefix="VIDEOFORGE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        validate_default=True,
    )

    # --- Application identity ------------------------------------------------
    app_name: str = "VIDEOFORGE AI"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False
    data_dir: Path = Field(default=Path("./data"))
    temp_dir: Path = Field(default=Path("./data/tmp"))
    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "json"

    # --- Database ------------------------------------------------------------
    # Abstracted behind a SQLAlchemy URL so PostgreSQL can be introduced later
    # by simply changing this value.
    database_url: str = "sqlite:///./data/videoforge.db"
    db_echo: bool = False

    # --- AI / local inference ------------------------------------------------
    ollama_base_url: str = "http://localhost:11434"
    default_llm_model: str = "llama3.1:8b"
    fallback_llm_model: str = "llama3.1:8b"
    request_timeout_seconds: float = Field(default=120.0, gt=0)
    # Cloud LLM providers (free tiers). STRICTLY OPT-IN PER PROJECT — a prompt
    # never leaves this machine unless the project sets
    # ``settings.llm_cloud_opt_in: true`` or the pipeline inputs carry
    # ``llm_cloud_opt_in: true``. Keys are environment-only; never DB/logs.
    groq_api_key: str | None = None            # VIDEOFORGE_GROQ_API_KEY
    gemini_api_key: str | None = None          # VIDEOFORGE_GEMINI_API_KEY
    openrouter_api_key: str | None = None      # VIDEOFORGE_OPENROUTER_API_KEY
    groq_model: str = "openai/gpt-oss-120b"    # VIDEOFORGE_GROQ_MODEL
    gemini_model: str = "gemini-2.5-flash"     # VIDEOFORGE_GEMINI_MODEL
    openrouter_model: str = "openrouter/free"  # VIDEOFORGE_OPENROUTER_MODEL
    llm_cloud_chain: list[str] = Field(        # VIDEOFORGE_LLM_CLOUD_CHAIN
        default_factory=lambda: ["groq", "gemini", "openrouter"],
    )
    llm_circuit_breaker_seconds: int = Field(default=600, ge=0)  # VIDEOFORGE_LLM_CIRCUIT_BREAKER_SECONDS

    # --- Multimedia tools ----------------------------------------------------
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    whisper_model: str = "base"
    whisper_device: Literal["cpu", "cuda"] = "cpu"
    piper_bin: str = "piper"
    piper_model_dir: Path | None = None
    ffmpeg_preset: str = "veryfast"
    # Free/open-source creative engines (all optional; skills degrade with a
    # clear error when the binary is absent). Absolute paths or PATH names.
    manim_bin: str = "manim"
    blender_bin: str = "blender"
    blender_timeout_seconds: int = Field(default=900, ge=30)
    # --- HyperFrames / autonomous tooling --------------------------------------
    # Directory containing a Node >= 22.19 binary (portable or system install).
    # HyperFrames refuses to run on older Node; doctor fails on < 22.19.
    hyperframes_node_dir: str | None = None      # VIDEOFORGE_HYPERFRAMES_NODE_DIR
    hyperframes_cache_dir: Path | None = None    # VIDEOFORGE_HYPERFRAMES_CACHE_DIR
    node_bin: str = "node"                       # VIDEOFORGE_NODE_BIN
    npx_bin: str = "npx"                         # VIDEOFORGE_NPX_BIN
    npm_bin: str = "npm"                         # VIDEOFORGE_NPM_BIN
    # Render quality preset: preview (draft), standard (looks), high (delivery).
    quality_profile: Literal["preview", "standard", "high"] = "standard"  # VIDEOFORGE_QUALITY_PROFILE

    # --- MCP / external connectors -----------------------------------------
    # Opt-in only. Maps a server name to {"command": [...], "tools": [...]}.
    mcp_servers: dict = Field(default_factory=dict)
    # Hostnames external API skills may call (e.g. "en.wikipedia.org").
    external_api_allowlist: list[str] = Field(default_factory=list)
    # YouTube Data API v3 key (user's own quota; optional). Never logged.
    youtube_api_key: str | None = None

    # --- Resource management (memory-aware processing) -----------------------
    max_concurrency: int = Field(default=2, ge=1, le=16)
    max_memory_mb: int = Field(default=1500, ge=256)
    low_memory_threshold_mb: int = Field(default=300, ge=64)
    prefer_small_models: bool = False

    # --- Persistent jobs / workers ------------------------------------------
    job_poll_interval_seconds: float = Field(default=5.0, gt=0)
    max_retries: int = Field(default=3, ge=0)
    default_job_timeout_seconds: float = Field(default=1800.0, gt=0)

    # --- Security ------------------------------------------------------------
    allowed_media_extensions: list[str] = Field(
        default_factory=lambda: list(DEFAULT_MEDIA_EXTENSIONS)
    )
    max_upload_bytes: int = Field(default=2 * 1024 * 1024 * 1024, ge=1024)
    # Cap on safe subprocess execution wall-time (seconds).
    tool_execution_timeout_seconds: float = Field(default=600.0, gt=0)

    @model_validator(mode="after")
    def _normalise_extensions(self) -> "AppConfig":
        self.allowed_media_extensions = [
            ext.lower() if ext.startswith(".") else f".{ext.lower()}"
            for ext in self.allowed_media_extensions
        ]
        return self

    # --- Helpers -------------------------------------------------------------

    def resolved_data_dir(self) -> Path:
        return self.data_dir.expanduser().resolve()

    def resolved_temp_dir(self) -> Path:
        return self.temp_dir.expanduser().resolve()

    def ensure_dirs(self) -> None:
        """Create the data and temporary directories if they do not exist.

        Safe to call repeatedly; idempotent.
        """
        if self.environment != "test":
            self.resolved_data_dir().mkdir(parents=True, exist_ok=True)
            self.resolved_temp_dir().mkdir(parents=True, exist_ok=True)

    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


_config_override: AppConfig | None = None


@lru_cache(maxsize=1)
def _cached_config() -> AppConfig:
    return AppConfig()


def get_config() -> AppConfig:
    """Return the process-wide application configuration (singleton)."""
    if _config_override is not None:
        return _config_override
    return _cached_config()


def set_config(config: AppConfig) -> None:
    """Inject a configuration object, overriding the environment-loaded one.

    Primarily used by the test-suite to run against an in-memory database or
    a temporary directory without touching environment variables.
    """
    global _config_override
    _config_override = config


def reset_config() -> None:
    """Restore the environment-loaded configuration and clear caches."""
    global _config_override
    _config_override = None
    _cached_config.cache_clear()


def from_env() -> AppConfig:
    """Force (re)load of configuration from the environment.

    Useful after environment variables have been mutated between tests.
    """
    _cached_config.cache_clear()
    return get_config()
