"""Skill registry routes (Skill Marketplace / Manager page)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from videoforge.api.deps import ServicesDep, SessionDep
from videoforge.api.schemas import SkillToggle
from videoforge.core.exceptions import NotFoundError, SkillError

router = APIRouter(tags=["skills"])


@router.get("/skills")
def list_skills(services: ServicesDep, session: SessionDep) -> list[dict]:
    from videoforge.db.repositories.catalogue_repo import SkillCatalogueRepository

    registered = services.registry.list()
    persisted = {row.skill_id: row for row in SkillCatalogueRepository(session).list(limit=500)}
    out = []
    for skill in registered:
        row = persisted.get(skill["skill_id"])
        skill["enabled"] = services.registry.is_enabled(skill["skill_id"])
        skill["persisted_id"] = row.id if row else None
        out.append(skill)
    return out


@router.get("/skills/health")
def skills_health(services: ServicesDep) -> dict:
    return services.registry.health()


@router.post("/skills/{skill_id}/toggle")
def toggle_skill(skill_id: str, payload: SkillToggle, services: ServicesDep, session: SessionDep) -> dict:
    try:
        if payload.enabled:
            services.registry.enable(skill_id)
        else:
            services.registry.disable(skill_id)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="skill not found")
    except SkillError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    from videoforge.db.repositories.catalogue_repo import SkillCatalogueRepository

    SkillCatalogueRepository(session).set_enabled(skill_id, payload.enabled)
    session.commit()
    return {"skill_id": skill_id, "enabled": payload.enabled}
