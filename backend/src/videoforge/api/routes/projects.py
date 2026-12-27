"""Project and media-asset routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse

from videoforge.api.deps import ServicesDep, SessionDep
from videoforge.core.logging import get_logger

logger = get_logger(__name__)
from videoforge.api.schemas import (
    ProjectCreate,
    ProjectOut,
    iso,
)
from videoforge.core.config import get_config
from videoforge.core.validation import safe_filename
from videoforge.db.repositories.media_repo import MediaRepository
from videoforge.db.repositories.project_repo import ProjectRepository
from videoforge.agents.utils import sha256_file

router = APIRouter(tags=["projects"])


def _project_out(p) -> ProjectOut:
    return ProjectOut(
        id=p.id, name=p.name, slug=p.slug, description=p.description or "",
        topic=p.topic or "", video_type=p.video_type, target_resolution=p.target_resolution,
        status=p.status, created_at=iso(p.created_at), updated_at=iso(p.updated_at),
    )


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(payload: ProjectCreate, services: ServicesDep, session: SessionDep) -> ProjectOut:
    repo = ProjectRepository(session)
    project = repo.create_project(
        name=payload.name,
        description=payload.description,
        topic=payload.topic,
        video_type=payload.video_type,
        target_resolution=payload.target_resolution,
        settings=payload.settings,
    )
    session.commit()
    try:  # auto-create the project folder layout (spec section 2); idempotent
        from videoforge.services.project_layout import ensure_project_layout

        ensure_project_layout(services.config.resolved_data_dir(), project.id,
                              name=project.name, topic=project.topic,
                              settings=dict(project.settings or {}))
    except Exception:
        logger.warning("project layout creation failed; continuing", project_id=project.id)
    return _project_out(project)


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(session: SessionDep, limit: int = 100, offset: int = 0) -> list[ProjectOut]:
    repo = ProjectRepository(session)
    return [_project_out(p) for p in repo.list(limit=limit, offset=offset)]


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, session: SessionDep) -> ProjectOut:
    repo = ProjectRepository(session)
    project = repo.get(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return _project_out(project)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: int, session: SessionDep) -> None:
    repo = ProjectRepository(session)
    project = repo.get(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    repo.delete(project)
    session.commit()


@router.get("/projects/{project_id}/assets")
def list_assets(project_id: int, session: SessionDep) -> list[dict]:
    repo = MediaRepository(session)
    return [
        {
            "id": a.id, "filename": a.filename, "source": a.source,
            "licence": a.licence, "source_url": a.source_url,
            "mime_type": a.mime_type, "width": a.width, "height": a.height,
            "duration_seconds": a.duration_seconds, "file_size_bytes": a.file_size_bytes,
            "created_at": iso(a.created_at),
        }
        for a in repo.list_by_project(project_id)
    ]


@router.post("/projects/{project_id}/assets/upload", status_code=201)
async def upload_asset(project_id: int, file: UploadFile, session: SessionDep, services: ServicesDep) -> dict:
    config = get_config()
    project = ProjectRepository(session).get(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    filename = safe_filename(file.filename or "upload.bin")
    ext = Path(filename).suffix.lower()
    if ext not in config.allowed_media_extensions:
        raise HTTPException(status_code=422, detail=f"file extension {ext!r} is not allowed")

    target_dir = Path(config.resolved_data_dir()) / "projects" / str(project_id) / "media" / "uploads"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / filename

    size = 0
    with open(target, "wb") as out:
        while chunk := await file.read(1024 * 512):
            size += len(chunk)
            if size > config.max_upload_bytes:
                out.close()
                target.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="file exceeds the configured upload cap")
            out.write(chunk)

    repo = MediaRepository(session)
    asset = repo.add_asset(
        project_id=project_id,
        filename=filename,
        stored_path=str(target),
        source="upload",
        licence="owned",
        mime_type="",
        file_size_bytes=size,
        checksum=sha256_file(target),
    )
    session.commit()
    return {"id": asset.id, "filename": asset.filename, "file_size_bytes": size, "checksum": asset.checksum}


@router.get("/assets/{asset_id}/file")
def get_asset_file(asset_id: int, session: SessionDep) -> FileResponse:
    repo = MediaRepository(session)
    asset = repo.get(asset_id)
    if asset is None or not Path(asset.stored_path).is_file():
        raise HTTPException(status_code=404, detail="asset not found or missing on disk")
    return FileResponse(asset.stored_path, filename=asset.filename)
