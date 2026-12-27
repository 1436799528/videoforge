"""Repositories for media assets, transcripts and voiceovers."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from videoforge.db.models.media import MediaAsset, Transcript, Voiceover
from videoforge.db.repositories.base import SQLAlchemyRepository


class MediaRepository(SQLAlchemyRepository[MediaAsset]):
    model = MediaAsset  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def add_asset(
        self,
        *,
        project_id: int,
        filename: str = "",
        stored_path: str = "",
        source: str = "generated",
        source_url: str = "",
        licence: str = "owned",
        mime_type: str = "",
        width: int = 0,
        height: int = 0,
        duration_seconds: float = 0.0,
        checksum: str = "",
        metadata: Optional[dict] = None,
    ) -> MediaAsset:
        asset = MediaAsset(
            project_id=project_id,
            filename=filename,
            stored_path=stored_path,
            source=source,
            source_url=source_url,
            licence=licence,
            mime_type=mime_type,
            width=width,
            height=height,
            duration_seconds=duration_seconds,
            checksum=checksum,
            meta=metadata or {},  # stored in the "metadata" column
        )
        return self.add(asset)

    def list_by_project(self, project_id: int, *, source: Optional[str] = None) -> list[MediaAsset]:
        stmt = select(MediaAsset).where(MediaAsset.project_id == project_id)
        if source:
            stmt = stmt.where(MediaAsset.source == source)
        stmt = stmt.order_by(MediaAsset.id.desc())
        return list(self.session.scalars(stmt))


class TranscriptRepository(SQLAlchemyRepository[Transcript]):
    model = Transcript  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def add_transcript(
        self,
        *,
        project_id: int,
        content: str,
        language: str = "en",
        source: str = "provided",
        media_asset_id: Optional[int] = None,
        segments: Optional[list] = None,
        confidence: Optional[float] = None,
    ) -> Transcript:
        t = Transcript(
            project_id=project_id,
            content=content,
            language=language,
            source=source,
            media_asset_id=media_asset_id,
            segments=segments or [],
            confidence=confidence,
        )
        return self.add(t)


class VoiceoverRepository(SQLAlchemyRepository[Voiceover]):
    model = Voiceover  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def add_voiceover(
        self,
        *,
        project_id: int,
        text: str,
        audio_path: str = "",
        voice: str = "piper:en_US-lessac-medium",
        engine: str = "fallback",
        script_id: Optional[int] = None,
        scene_id: Optional[int] = None,
        duration_seconds: float = 0.0,
    ) -> Voiceover:
        v = Voiceover(
            project_id=project_id,
            text=text,
            audio_path=audio_path,
            voice=voice,
            engine=engine,
            script_id=script_id,
            scene_id=scene_id,
            duration_seconds=duration_seconds,
            status="ready",
        )
        return self.add(v)
