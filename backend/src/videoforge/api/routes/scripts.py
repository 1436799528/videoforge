"""Scripts and scenes routes (Script Editor / Scene Planner pages)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from videoforge.api.deps import ServicesDep, SessionDep
from videoforge.api.schemas import ScriptGenerateRequest, ScriptUpdateRequest, iso
from videoforge.core.validation import validate_non_empty
from videoforge.agents.base import AgentTask

router = APIRouter(tags=["scripts"])


def _script_dict(script) -> dict:
    return {
        "id": script.id,
        "project_id": script.project_id,
        "title": script.title,
        "topic": script.topic,
        "tone": script.tone,
        "language": script.language,
        "content": script.content,
        "word_count": script.word_count,
        "status": script.status,
        "model_used": script.model_used,
        "created_at": iso(script.created_at),
        "updated_at": iso(script.updated_at),
    }


def _scene_dict(scene) -> dict:
    return {
        "id": scene.id,
        "index": scene.index,
        "title": scene.title,
        "description": scene.description,
        "narration": scene.narration,
        "visual_notes": scene.visual_notes,
        "duration_seconds": scene.duration_seconds,
        "status": scene.status,
    }


@router.get("/projects/{project_id}/scripts")
def list_project_scripts(project_id: int, session: SessionDep) -> list[dict]:
    from videoforge.db.repositories.script_repo import ScriptRepository

    return [_script_dict(s) for s in ScriptRepository(session).list_by_project(project_id)]


@router.post("/projects/{project_id}/scripts/generate", status_code=201)
async def generate_script(project_id: int, payload: ScriptGenerateRequest,
                          services: ServicesDep, session: SessionDep) -> dict:
    from videoforge.db.repositories.project_repo import ProjectRepository

    if ProjectRepository(session).get(project_id) is None:
        raise HTTPException(status_code=404, detail="project not found")
    topic = validate_non_empty(payload.topic, field="topic")
    task = AgentTask(
        project_id=project_id,
        instruction=topic,
        inputs={
            "topic": topic,
            "tone": payload.tone,
            "language": payload.language,
            "word_count": payload.word_count,
            "research_summary": payload.research_summary,
        },
    )
    import asyncio

    result = await asyncio.to_thread(services.orchestrator.run_agent, "scriptwriting", task)
    if result.status != "success":
        raise HTTPException(status_code=500, detail=result.error or "script generation failed")
    return result.output


@router.get("/scripts/{script_id}")
def get_script(script_id: int, session: SessionDep) -> dict:
    from videoforge.db.repositories.script_repo import ScriptRepository

    script = ScriptRepository(session).get(script_id)
    if script is None:
        raise HTTPException(status_code=404, detail="script not found")
    return _script_dict(script)


@router.put("/scripts/{script_id}")
def update_script(script_id: int, payload: ScriptUpdateRequest, session: SessionDep) -> dict:
    from videoforge.db.repositories.script_repo import ScriptRepository

    script = ScriptRepository(session).get(script_id)
    if script is None:
        raise HTTPException(status_code=404, detail="script not found")
    script.content = payload.content
    if payload.title:
        script.title = payload.title[:512]
    script.word_count = len(payload.content.split())
    session.commit()
    return _script_dict(script)


@router.get("/scripts/{script_id}/scenes")
def list_scenes(script_id: int, session: SessionDep) -> list[dict]:
    from videoforge.db.repositories.script_repo import SceneRepository, ScriptRepository

    if ScriptRepository(session).get(script_id) is None:
        raise HTTPException(status_code=404, detail="script not found")
    return [_scene_dict(s) for s in SceneRepository(session).list_by_script(script_id)]


@router.post("/scripts/{script_id}/scenes/generate", status_code=201)
async def generate_scenes(script_id: int, services: ServicesDep, session: SessionDep,
                          target_scenes: int = 8) -> dict:
    from videoforge.db.repositories.script_repo import ScriptRepository

    script = ScriptRepository(session).get(script_id)
    if script is None:
        raise HTTPException(status_code=404, detail="script not found")
    target = max(1, min(int(target_scenes), 60))
    task = AgentTask(project_id=script.project_id, instruction="scene planning",
                     inputs={"script_id": script_id, "target_scenes": target})
    import asyncio

    result = await asyncio.to_thread(services.orchestrator.run_agent, "scene_planning", task)
    if result.status != "success":
        raise HTTPException(status_code=500, detail=result.error or "scene planning failed")
    return result.output
