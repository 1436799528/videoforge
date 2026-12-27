"""Media assets, transcripts and generated voiceovers."""

from __future__ import annotations

from sqlalchemy import JSON, Enum as SAEnum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from videoforge.db.base import Base, IdMixin, TimestampMixin


class MediaAsset(Base, IdMixin, TimestampMixin):
    __tablename__ = "media_assets"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(512), default="")
    original_path: Mapped[str] = mapped_column(Text, default="")
    stored_path: Mapped[str] = mapped_column(Text, default="")
    # Where the asset came from (copyright safeguard - section F).
    source: Mapped[str] = mapped_column(String(64), default="generated")  # generated|upload|licensed|acquired
    source_url: Mapped[str] = mapped_column(Text, default="")
    licence: Mapped[str] = mapped_column(String(128), default="owned")
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    mime_type: Mapped[str] = mapped_column(String(128), default="")
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    checksum: Mapped[str] = mapped_column(String(128), default="")
    # Mapped to the "metadata" column (attribute name avoids the reserved
    # declarative attribute).
    meta: Mapped[dict] = mapped_column("metadata", JSON, default=dict)

    project: Mapped["Project"] = relationship("Project", back_populates="media_assets")  # noqa: F821
    transcripts: Mapped[list["Transcript"]] = relationship(  # noqa: F821
        "Transcript", back_populates="media_asset", cascade="all, delete-orphan"
    )


TRANSCRIPT_SOURCES = ("whisper", "provided", "youtube", "manual")


class Transcript(Base, IdMixin, TimestampMixin):
    __tablename__ = "transcripts"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    media_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    language: Mapped[str] = mapped_column(String(16), default="en")
    content: Mapped[str] = mapped_column(Text, default="")
    segments: Mapped[list] = mapped_column(JSON, default=list)  # list of {start,end,text}
    source: Mapped[str] = mapped_column(
        SAEnum(*TRANSCRIPT_SOURCES, name="transcript_source"), default="provided"
    )
    confidence: Mapped[float | None] = mapped_column(nullable=True)

    project: Mapped["Project"] = relationship("Project", back_populates="transcripts")  # noqa: F821
    media_asset: Mapped["MediaAsset | None"] = relationship("MediaAsset", back_populates="transcripts")  # noqa: F821


VOICEOVER_ENGINES = ("piper", "fallback", "external")


class Voiceover(Base, IdMixin, TimestampMixin):
    __tablename__ = "voiceovers"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    script_id: Mapped[int | None] = mapped_column(
        ForeignKey("scripts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    scene_id: Mapped[int | None] = mapped_column(
        ForeignKey("scenes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    voice: Mapped[str] = mapped_column(String(128), default="piper:en_US-lessac-medium")
    audio_path: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, default="")
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    engine: Mapped[str] = mapped_column(
        SAEnum(*VOICEOVER_ENGINES, name="voiceover_engine"), default="fallback"
    )
    status: Mapped[str] = mapped_column(String(32), default="ready")

    project: Mapped["Project"] = relationship("Project", back_populates="voiceovers")  # noqa: F821
    script: Mapped["Script | None"] = relationship("Script", back_populates="voiceovers")  # noqa: F821
