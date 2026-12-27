"""Dashboard, logs, settings and health routes."""

from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException

from videoforge.api.deps import ServicesDep, SessionDep
from videoforge.api.schemas import SettingUpdate

router = APIRouter(tags=["system"])

_BOOT_TS = time.time()


@router.get("/health")
def health(services: ServicesDep) -> dict:
    return {
        "status": "ok",
        "app": services.config.app_name,
        "version": services.config.app_version,
        "uptime_seconds": round(time.time() - _BOOT_TS, 1),
        "database": services.config.database_url.split("://")[0],
        "resources": services.resource_monitor.snapshot().__dict__,
        "skills": services.registry.health(),
    }


@router.get("/dashboard")
def dashboard(services: ServicesDep, session: SessionDep) -> dict:
    from sqlalchemy import func, select

    from videoforge.db.models import (
        EditingJob,
        Export,
        MediaAsset,
        ProductionTask,
        Project,
        Script,
    )

    def count(model) -> int:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)

    recent_projects = session.scalars(
        select(Project).order_by(Project.id.desc()).limit(5)
    ).all()
    recent_jobs = session.scalars(
        select(EditingJob).order_by(EditingJob.id.desc()).limit(5)
    ).all()

    return {
        "counts": {
            "projects": count(Project),
            "scripts": count(Script),
            "media_assets": count(MediaAsset),
            "jobs": count(EditingJob),
            "tasks": count(ProductionTask),
            "exports": count(Export),
        },
        "resources": services.resource_monitor.snapshot().__dict__,
        "recent_projects": [
            {"id": p.id, "name": p.name, "status": p.status, "video_type": p.video_type}
            for p in recent_projects
        ],
        "recent_jobs": [
            {"id": j.id, "name": j.name, "status": j.status, "progress": j.progress,
             "project_id": j.project_id}
            for j in recent_jobs
        ],
    }


@router.get("/logs")
def list_logs(session: SessionDep, project_id: int | None = None, limit: int = 100) -> list[dict]:
    from videoforge.db.repositories.system_repo import LogRepository

    limit = max(1, min(limit, 500))
    rows = LogRepository(session).list_recent(project_id=project_id, limit=limit)
    return [
        {
            "id": row.id, "level": row.level, "logger": row.logger,
            "message": row.message, "project_id": row.project_id,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


@router.get("/settings")
def list_settings(session: SessionDep) -> list[dict]:
    from videoforge.db.repositories.system_repo import SettingRepository

    return [
        {"key": row.key, "value": row.value, "description": row.description}
        for row in SettingRepository(session).list(limit=500)
    ]


@router.put("/settings")
def put_setting(payload: SettingUpdate, session: SessionDep) -> dict:
    from videoforge.db.repositories.system_repo import SettingRepository

    row = SettingRepository(session).put(
        key=payload.key, value=payload.value, description=payload.description
    )
    session.commit()
    return {"key": row.key, "value": row.value}


@router.get("/settings/{key}")
def get_setting(key: str, session: SessionDep) -> dict:
    from videoforge.db.repositories.system_repo import SettingRepository

    row = SettingRepository(session).get(key)
    if row is None:
        raise HTTPException(status_code=404, detail="setting not found")
    return {"key": row.key, "value": row.value, "description": row.description}
