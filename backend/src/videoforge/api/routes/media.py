"""Research, trends, voiceovers, subtitles and exports routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from videoforge.agents.base import AgentTask
from videoforge.api.deps import ServicesDep, SessionDep
from videoforge.api.schemas import iso

router = APIRouter(tags=["media"])


# --- Research & trends ---------------------------------------------------------
class ResearchRunRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=512)
    urls: list[str] = Field(default_factory=list, max_length=10)
    sources: list[dict] = Field(default_factory=list, max_length=10)


@router.get("/projects/{project_id}/research")
def list_research(project_id: int, session: SessionDep) -> list[dict]:
    from videoforge.db.repositories.research_repo import ResearchRepository

    return [
        {
            "id": s.id, "title": s.title, "url": s.url, "source_type": s.source_type,
            "licence": s.licence, "snippet": s.snippet,
            "retrieved_at": iso(s.retrieved_at),
        }
        for s in ResearchRepository(session).list_by_project(project_id)
    ]


@router.post("/projects/{project_id}/research/run")
async def run_research(project_id: int, payload: ResearchRunRequest,
                       services: ServicesDep, session: SessionDep) -> dict:
    from videoforge.db.repositories.project_repo import ProjectRepository

    if ProjectRepository(session).get(project_id) is None:
        raise HTTPException(status_code=404, detail="project not found")
    import asyncio

    task = AgentTask(
        project_id=project_id,
        instruction=payload.topic,
        inputs={"topic": payload.topic, "urls": payload.urls, "sources": payload.sources},
    )
    result = await asyncio.to_thread(services.orchestrator.run_agent, "research", task)
    if result.status == "failed":
        raise HTTPException(status_code=500, detail=result.error or "research failed")
    return result.output


@router.get("/projects/{project_id}/trends")
def list_trends(project_id: int, session: SessionDep) -> list[dict]:
    from videoforge.db.repositories.research_repo import ResearchRepository

    return [
        {
            "id": t.id, "topic": t.topic, "platform": t.platform, "signal": t.signal,
            "score": t.score, "observed_at": iso(t.observed_at),
        }
        for t in ResearchRepository(session).top_trends(project_id=project_id)
    ]


# --- Voiceovers ----------------------------------------------------------------
class VoiceGenerateRequest(BaseModel):
    text: str = Field(default="", max_length=20000)
    script_id: int | None = None
    voice: str = Field(default="piper:en_US-lessac-medium", max_length=128)


@router.get("/projects/{project_id}/voiceovers")
def list_voiceovers(project_id: int, session: SessionDep) -> list[dict]:
    from sqlalchemy import select

    from videoforge.db.models.media import Voiceover

    rows = session.scalars(
        select(Voiceover).where(Voiceover.project_id == project_id).order_by(Voiceover.id)
    ).all()
    return [
        {
            "id": v.id, "voice": v.voice, "engine": v.engine, "status": v.status,
            "duration_seconds": v.duration_seconds, "scene_id": v.scene_id,
            "audio_path": v.audio_path, "created_at": iso(v.created_at),
            "text_preview": (v.text or "")[:160],
        }
        for v in rows
    ]


@router.post("/projects/{project_id}/voiceovers/generate", status_code=201)
async def generate_voiceover(project_id: int, payload: VoiceGenerateRequest,
                             services: ServicesDep, session: SessionDep) -> dict:
    from videoforge.db.repositories.project_repo import ProjectRepository

    if ProjectRepository(session).get(project_id) is None:
        raise HTTPException(status_code=404, detail="project not found")
    if not payload.text.strip() and payload.script_id is None:
        raise HTTPException(status_code=422, detail="provide text or script_id")
    import asyncio

    task = AgentTask(
        project_id=project_id,
        instruction="voice generation",
        inputs={"text": payload.text, "script_id": payload.script_id, "voice": payload.voice},
    )
    result = await asyncio.to_thread(services.orchestrator.run_agent, "voice_generation", task)
    if result.status != "success":
        raise HTTPException(status_code=500, detail=result.error or "voice generation failed")
    return result.output


@router.get("/voiceovers/{voiceover_id}/file")
def get_voiceover_file(voiceover_id: int, session: SessionDep) -> FileResponse:
    from videoforge.db.models.media import Voiceover

    voice = session.get(Voiceover, voiceover_id)
    if voice is None or not Path(voice.audio_path).is_file():
        raise HTTPException(status_code=404, detail="voiceover not found or missing on disk")
    return FileResponse(voice.audio_path, media_type="audio/wav")


# --- Subtitles -----------------------------------------------------------------
@router.get("/projects/{project_id}/subtitles")
def get_subtitles(project_id: int) -> dict:
    base = Path(get_config_root()) / "projects" / str(project_id) / "subtitles"
    srt = base / "subtitles.srt"
    if not srt.is_file():
        raise HTTPException(status_code=404, detail="no subtitles generated yet")
    return {
        "project_id": project_id,
        "srt_path": str(srt),
        "srt": srt.read_text(encoding="utf-8"),
    }


def get_config_root() -> str:
    from videoforge.core.config import get_config

    return str(get_config().resolved_data_dir())


# --- Exports -------------------------------------------------------------------
@router.get("/projects/{project_id}/exports")
def list_exports(project_id: int, session: SessionDep) -> list[dict]:
    from sqlalchemy import select

    from videoforge.db.models.editing import Export

    rows = session.scalars(
        select(Export).where(Export.project_id == project_id).order_by(Export.id.desc())
    ).all()
    return [
        {
            "id": e.id, "format": e.format, "resolution": e.resolution,
            "status": e.status, "file_size_bytes": e.file_size_bytes,
            "duration_seconds": e.duration_seconds, "checksum": e.checksum,
            "created_at": iso(e.created_at),
        }
        for e in rows
    ]


@router.get("/exports/{export_id}/file")
def get_export_file(export_id: int, session: SessionDep) -> FileResponse:
    from videoforge.db.models.editing import Export

    export = session.get(Export, export_id)
    if export is None or not Path(export.file_path).is_file():
        raise HTTPException(status_code=404, detail="export not found or missing on disk")
    return FileResponse(export.file_path, media_type="video/mp4",
                        filename=Path(export.file_path).name)
