"""Agent, pipeline and job routes."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException

from videoforge.core.logging import get_logger

logger = get_logger(__name__)

from videoforge.agents.base import AgentTask
from videoforge.agents.orchestrator import Orchestrator
from videoforge.api.deps import ServicesDep, SessionDep
from videoforge.api.schemas import AgentRunRequest, PipelineRunRequest, PipelineInputs
from videoforge.core.exceptions import NotFoundError, VideoForgeError
from videoforge.db.repositories.project_repo import ProjectRepository

router = APIRouter(tags=["agents", "pipeline"])


@router.get("/agents")
def list_agents(services: ServicesDep, session: SessionDep) -> list[dict]:
    """Agent catalogue merged with persisted enablement state."""
    from videoforge.db.repositories.catalogue_repo import AgentCatalogueRepository

    persisted = {
        row.name: row for row in AgentCatalogueRepository(session).list(limit=100)
    }
    out = []
    for agent in services.orchestrator.agents():
        described = agent.describe()
        row = persisted.get(described["name"])
        described["enabled"] = bool(row.enabled) if row else True
        described["id"] = row.id if row else None
        out.append(described)
    return out


@router.get("/agents/health")
def agents_health(services: ServicesDep) -> dict:
    return services.orchestrator.health()


@router.get("/agents/{agent_name}")
def get_agent(agent_name: str, services: ServicesDep) -> dict:
    try:
        return services.orchestrator.agent(agent_name).describe()
    except NotFoundError:
        raise HTTPException(status_code=404, detail="agent not found")


@router.post("/agents/{agent_name}/run")
async def run_agent(agent_name: str, payload: AgentRunRequest, services: ServicesDep) -> dict:
    try:
        services.orchestrator.agent(agent_name)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="agent not found")
    task = AgentTask(project_id=payload.project_id, instruction=payload.instruction,
                     inputs=payload.inputs)
    result = await asyncio.to_thread(services.orchestrator.run_agent, agent_name, task)
    return {
        "agent": agent_name,
        "status": result.status,
        "output": result.output,
        "artifacts": result.artifacts,
        "error": result.error,
        "duration_ms": result.duration_ms,
    }


# --- Pipeline -----------------------------------------------------------------
def _build_inputs(request_inputs: PipelineInputs) -> dict:
    topic = request_inputs.topic.strip()
    return {
        "topic": topic,
        "urls": request_inputs.urls,
        "sources": request_inputs.sources,
        "youtube_query": request_inputs.youtube_query.strip() or topic,
        "word_count": request_inputs.word_count,
        "target_scenes": request_inputs.target_scenes,
        "tone": request_inputs.tone,
        "language": request_inputs.language,
        "resolution": request_inputs.resolution,
        "title": request_inputs.title,
        "voice": request_inputs.voice,
        "media_dir": request_inputs.media_dir,
        "download_commons": request_inputs.download_commons,
        "max_results": request_inputs.max_results,
        "llm_cloud_opt_in": request_inputs.llm_cloud_opt_in,
    }


@router.post("/pipeline/run", status_code=202)
async def run_pipeline(payload: PipelineRunRequest, services: ServicesDep, session: SessionDep) -> dict:
    orchestrator: Orchestrator = services.orchestrator

    # Resolve or create the project.
    project_id = payload.project_id
    if project_id is None:
        if payload.project is None:
            raise HTTPException(status_code=422, detail="provide project_id or project")
        repo = ProjectRepository(session)
        project = repo.create_project(
            name=payload.project.name,
            description=payload.project.description,
            topic=payload.project.topic,
            video_type=payload.project.video_type,
            target_resolution=payload.project.target_resolution,
            settings=payload.project.settings,
        )
        session.commit()
        project_id = project.id
        try:  # auto-create layout on auto-created projects too
            from videoforge.services.project_layout import ensure_project_layout

            ensure_project_layout(services.config.resolved_data_dir(), project_id,
                                  name=project.name, topic=project.topic,
                                  settings=dict(project.settings or {}))
        except Exception:
            logger.warning("project layout creation failed; continuing", project_id=project_id)
    else:
        repo = ProjectRepository(session)
        if repo.get(project_id) is None:
            raise HTTPException(status_code=404, detail="project not found")

    inputs = _build_inputs(payload.inputs)
    if not inputs["topic"]:
        raise HTTPException(status_code=422, detail="inputs.topic is required")

    if payload.background:
        # Persist a queued job; the background worker executes it.
        from videoforge.db.repositories.job_repo import EditingJobRepository

        job = EditingJobRepository(session).create_job(
            project_id=project_id, name="Autonomous pipeline (queued)", settings=inputs
        )
        session.commit()
        return {"project_id": project_id, "job_id": job.id, "status": "queued",
                "message": "worker will pick up the job"}

    result = await asyncio.to_thread(orchestrator.run_pipeline, project_id, inputs)
    return {"project_id": project_id, **result}


@router.get("/pipeline/jobs/{job_id}")
def pipeline_status(job_id: int, services: ServicesDep) -> dict:
    try:
        return services.orchestrator.job_status(job_id)
    except NotFoundError:
        raise HTTPException(status_code=404, detail="job not found")


@router.post("/pipeline/jobs/{job_id}/resume")
async def resume_pipeline(job_id: int, services: ServicesDep) -> dict:
    try:
        result = await asyncio.to_thread(services.orchestrator.resume_pipeline, job_id)
        return {"job_id": job_id, **result}
    except NotFoundError:
        raise HTTPException(status_code=404, detail="job not found")
    except VideoForgeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
