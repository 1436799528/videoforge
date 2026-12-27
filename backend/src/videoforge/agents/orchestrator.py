"""The central orchestrator (section C).

Plans and executes the autonomous production workflow as a dependency-aware
sequence of specialist-agent tasks. Every task is persisted as a
``production_tasks`` row *before* it runs and updated afterwards, so an
interrupted run can be resumed:

* completed stages are not re-run (their persisted outputs feed later stages),
* failed stages are retried up to ``max_attempts`` and then left ``failed``,
* :meth:`Orchestrator.resume` restarts a failed/interrupted job from the first
  non-successful stage.

Execution is intentionally sequential by default: the target machine
(i7-8550U, 8 GB RAM) is safest running one heavy stage at a time, and the
per-stage outputs are large (script text, file paths), so parallelism buys
little here while raising memory pressure.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from videoforge.agents.base import Agent, AgentDependencies, AgentResult, AgentTask
from videoforge.agents.editing import (
    ExportAgent,
    FrameAnalysisAgent,
    MediaAcquisitionAgent,
    QualityAssuranceAgent,
    VideoEditingAgent,
)
from videoforge.agents.research import (
    ResearchAgent,
    TrendAnalysisAgent,
    VideoStructureAnalysisAgent,
    YouTubeDiscoveryAgent,
)
from videoforge.agents.scripting import (
    ScenePlanningAgent,
    ScriptwritingAgent,
    SubtitleAgent,
    VoiceGenerationAgent,
)
from videoforge.core.config import AppConfig
from videoforge.core.exceptions import NotFoundError
from videoforge.core.logging import get_logger
from videoforge.core.resource_monitor import ResourceMonitor
from videoforge.skills.registry import SkillRegistry

logger = get_logger(__name__)

AGENT_CLASSES: dict[str, type[Agent]] = {
    ResearchAgent.name: ResearchAgent,
    YouTubeDiscoveryAgent.name: YouTubeDiscoveryAgent,
    TrendAnalysisAgent.name: TrendAnalysisAgent,
    VideoStructureAnalysisAgent.name: VideoStructureAnalysisAgent,
    ScriptwritingAgent.name: ScriptwritingAgent,
    ScenePlanningAgent.name: ScenePlanningAgent,
    MediaAcquisitionAgent.name: MediaAcquisitionAgent,
    FrameAnalysisAgent.name: FrameAnalysisAgent,
    VoiceGenerationAgent.name: VoiceGenerationAgent,
    SubtitleAgent.name: SubtitleAgent,
    VideoEditingAgent.name: VideoEditingAgent,
    QualityAssuranceAgent.name: QualityAssuranceAgent,
    ExportAgent.name: ExportAgent,
}

# (stage key, agent name) in pipeline order. YouTube discovery is optional and
# runs only when a query is provided; it is skipped gracefully otherwise.
PIPELINE: list[tuple[str, str]] = [
    ("research", ResearchAgent.name),
    ("youtube_discovery", YouTubeDiscoveryAgent.name),
    ("trend_analysis", TrendAnalysisAgent.name),
    ("script", ScriptwritingAgent.name),
    ("scenes", ScenePlanningAgent.name),
    ("media", MediaAcquisitionAgent.name),
    ("voice", VoiceGenerationAgent.name),
    ("subtitles", SubtitleAgent.name),
    ("edit", VideoEditingAgent.name),
    ("qa", QualityAssuranceAgent.name),
    ("export", ExportAgent.name),
]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class StageSpec:
    key: str
    agent_name: str


class Orchestrator:
    """Plans, runs and resumes autonomous production workflows."""

    def __init__(
        self,
        *,
        config: AppConfig,
        skill_registry: SkillRegistry,
        resource_monitor: ResourceMonitor,
        session_factory: Any = None,
    ) -> None:
        self.config = config
        self.deps = AgentDependencies(
            config=config,
            registry=skill_registry,
            resource_monitor=resource_monitor,
            session_factory=session_factory,
        )
        self.resource_monitor = resource_monitor
        self._agents: dict[str, Agent] = {}

    # -- agent catalogue -----------------------------------------------------
    def agent(self, name: str) -> Agent:
        if name not in self._agents:
            cls = AGENT_CLASSES.get(name)
            if cls is None:
                raise NotFoundError(f"No agent registered under name {name!r}")
            self._agents[name] = cls(self.deps)
        return self._agents[name]

    def agents(self) -> list[Agent]:
        return [self.agent(name) for name in AGENT_CLASSES]

    def health(self) -> dict[str, Any]:
        return {
            "agents": [agent.describe() for agent in self.agents()],
            "agent_count": len(AGENT_CLASSES),
            "resource_snapshot": self.resource_monitor.snapshot().__dict__,
        }

    # -- running individual agents ---------------------------------------------
    def run_agent(self, name: str, task: AgentTask) -> AgentResult:
        return self.agent(name).run(task)

    # -- the autonomous pipeline -----------------------------------------------
    def run_pipeline(self, project_id: int, inputs: dict[str, Any], *, job_name: str = "Autonomous pipeline") -> dict[str, Any]:
        job_id = self._create_job(project_id, job_name, inputs)
        logger.info("pipeline started", project_id=project_id, job_id=job_id)
        try:
            state = self._execute(project_id, job_id, inputs, force=False)
        except Exception as exc:
            logger.exception("pipeline crashed", job_id=job_id)
            self._finish_job(job_id, "failed", error=f"{exc.__class__.__name__}: {exc}")
            raise
        return {"job_id": job_id, **state}

    def resume_pipeline(self, job_id: int) -> dict[str, Any]:
        job = self._get_job(job_id)
        inputs = dict(job.settings or {})
        self._reclaim_stale_tasks(job_id)
        self._mark_job_running(job_id)
        logger.info("pipeline resumed", job_id=job_id, project_id=job.project_id)
        state = self._execute(job.project_id, job_id, inputs, force=False)
        return {"job_id": job_id, **state}

    def job_status(self, job_id: int) -> dict[str, Any]:
        job = self._get_job(job_id)
        tasks = self._task_rows(job_id)
        return {
            "job": {
                "id": job.id,
                "project_id": job.project_id,
                "name": job.name,
                "status": job.status,
                "progress": job.progress,
                "checkpoint": job.checkpoint or {},
                "error": job.error,
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "updated_at": job.updated_at.isoformat() if job.updated_at else None,
            },
            "tasks": [
                {
                    "id": t.id,
                    "stage": t.task_type,
                    "agent": t.agent_name,
                    "status": t.status,
                    "attempt_count": t.attempt_count,
                    "error": t.error,
                    "output": t.output_payload or {},
                }
                for t in tasks
            ],
        }

    # -- internals -------------------------------------------------------------
    def _execute(self, project_id: int, job_id: int, inputs: dict[str, Any], *, force: bool) -> dict[str, Any]:
        # Rebuild outputs from persisted tasks (supports resume-after-restart).
        outputs: dict[str, dict[str, Any]] = {}
        for row in self._task_rows(job_id):
            if row.status == "success" and isinstance(row.output_payload, dict):
                outputs[row.task_type] = row.output_payload

        stage_inputs = self._stage_input_builders(project_id, inputs, outputs)
        completed = 0
        failed_stage: str | None = None
        total_stages = len(PIPELINE)

        for key, agent_name in PIPELINE:
            if key in outputs and not force:
                completed += 1
                continue  # stage already done (resume path)

            task_inputs = stage_inputs[key](outputs) if callable(stage_inputs[key]) else stage_inputs[key]
            if task_inputs is None:  # stage intentionally skipped
                self._record_task(job_id, project_id, key, agent_name, task_type=key,
                                  status="skipped", inputs={}, output={"reason": "not applicable"})
                completed += 1
                continue

            result = self._run_stage_with_retry(job_id, project_id, key, agent_name, task_inputs)
            if result is None or result.status == "failed":
                failed_stage = key
                break
            # Success or graceful skip — both advance the pipeline.
            outputs[key] = result.output
            completed += 1
            self._update_job_checkpoint(job_id, outputs, completed, total_stages)

        if failed_stage is None:
            self._finish_job(job_id, "success", progress=100.0, checkpoint={"completed": completed})
            return {"status": "success", "completed_stages": completed,
                    "outputs": outputs}

        self._finish_job(job_id, "failed", progress=round(completed / total_stages * 100, 1),
                         checkpoint={"completed": completed, "failed_stage": failed_stage},
                         error=f"pipeline failed at stage {failed_stage!r}")
        return {"status": "failed", "failed_stage": failed_stage,
                "completed_stages": completed, "outputs": outputs}

    def _cloud_opt_in(self, project_id: int, inputs: dict[str, Any]) -> bool:
        """Resolve cloud LLM opt-in: pipeline input override wins, else the
        project's ``settings.llm_cloud_opt_in``. Fails closed (False) on any
        error — a prompt must never leave the machine by accident."""
        if inputs.get("llm_cloud_opt_in") is not None:
            return bool(inputs["llm_cloud_opt_in"])
        try:
            if self.deps.session_factory is None:
                return False
            with self.deps.session_factory.create() as session:
                from videoforge.db.models.project import Project

                project = session.get(Project, project_id)
                settings = dict(project.settings or {}) if project is not None else {}
                return bool(settings.get("llm_cloud_opt_in", False))
        except Exception:
            logger.warning("cloud opt-in lookup failed; defaulting to False", project_id=project_id)
            return False

    # -- stage input wiring ------------------------------------------------------
    def _stage_input_builders(
        self,
        project_id: int,
        inputs: dict[str, Any],
        outputs: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        topic = str(inputs.get("topic") or "").strip()
        youtube_query = str(inputs.get("youtube_query") or topic).strip()
        cloud_opt_in = self._cloud_opt_in(project_id, inputs)

        def research_inputs(_o: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
            return {
                "topic": topic,
                "urls": inputs.get("urls") or [],
                "sources": inputs.get("sources") or [],
                "llm_cloud_opt_in": cloud_opt_in,
            }

        def youtube_inputs(_o: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
            # Discovery is optional; it self-skips without an API key.
            return {"query": youtube_query, "max_results": inputs.get("max_results") or 8}

        def trend_inputs(_o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            return {"topic": topic}

        def script_inputs(o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            summary = o.get("research", {}).get("summary", "") if o.get("research") else ""
            return {
                "topic": topic,
                "tone": inputs.get("tone") or "informative",
                "language": inputs.get("language") or "en",
                "word_count": inputs.get("word_count") or 700,
                "research_summary": summary,
                "title": inputs.get("title") or topic.title(),
                "llm_cloud_opt_in": cloud_opt_in,
            }

        def scene_inputs(o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            script_id = route_script_id(o)
            return {"script_id": script_id,
                    "target_scenes": inputs.get("target_scenes") or 8}

        def media_inputs(_o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            return {"query": topic, "max_results": 6,
                    "media_dir": inputs.get("media_dir"),
                    "download_commons": bool(inputs.get("download_commons") or False)}

        def voice_inputs(o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            return {"script_id": route_script_id(o),
                    "voice": inputs.get("voice") or "piper:en_US-lessac-medium"}

        def subtitle_inputs(o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            return {"script_id": route_script_id(o),
                    "total_seconds": o.get("voice", {}).get("total_seconds") or 0}

        def edit_inputs(o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            return {"script_id": route_script_id(o),
                    "resolution": inputs.get("resolution") or "720p",
                    "include_subtitle_track": True}

        def qa_inputs(o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            return {"path": o.get("edit", {}).get("output_path")}

        def export_inputs(o: dict[str, dict[str, Any]]) -> dict[str, Any]:
            return {"resolution": inputs.get("resolution") or "720p",
                    "path": o.get("edit", {}).get("output_path")}

        return {
            "research": research_inputs,
            "youtube_discovery": youtube_inputs,
            "trend_analysis": trend_inputs,
            "script": script_inputs,
            "scenes": scene_inputs,
            "media": media_inputs,
            "voice": voice_inputs,
            "subtitles": subtitle_inputs,
            "edit": edit_inputs,
            "qa": qa_inputs,
            "export": export_inputs,
        }

    # -- persistence helpers -----------------------------------------------------
    def _create_job(self, project_id: int, name: str, inputs: dict[str, Any]) -> int:
        if self.deps.session_factory is None:
            return 0
        with self.deps.session_factory.create() as session:
            from videoforge.db.repositories.job_repo import EditingJobRepository

            repo = EditingJobRepository(session)
            job = repo.create_job(project_id=project_id, name=name, settings=dict(inputs))
            job.status = "running"
            job.started_at = _utc_now()
            session.commit()
            return job.id

    def _mark_job_running(self, job_id: int) -> None:
        if self.deps.session_factory is None or job_id == 0:
            return
        with self.deps.session_factory.create() as session:
            from videoforge.db.models.editing import EditingJob

            job = session.get(EditingJob, job_id)
            if job and job.status != "running":
                job.status = "running"
                job.error = ""
                session.commit()

    def _get_job(self, job_id: int):
        if self.deps.session_factory is None:
            raise NotFoundError("no database session factory configured")
        with self.deps.session_factory.create() as session:
            from videoforge.db.models.editing import EditingJob

            job = session.get(EditingJob, job_id)
            if job is None:
                raise NotFoundError(f"editing job {job_id} not found")
            session.expunge(job)
            return job

    def _task_rows(self, job_id: int) -> list[Any]:
        if self.deps.session_factory is None or job_id == 0:
            return []
        with self.deps.session_factory.create() as session:
            from sqlalchemy import select

            from videoforge.db.models.editing import ProductionTask

            rows = session.scalars(
                select(ProductionTask).where(ProductionTask.editing_job_id == job_id).order_by(ProductionTask.id)
            ).all()
            for row in rows:
                session.expunge(row)
            return list(rows)

    def _record_task(self, job_id: int, project_id: int, stage: str, agent_name: str, *,
                     task_type: str, status: str, inputs: dict[str, Any],
                     output: dict[str, Any] | None = None, error: str = "") -> int | None:
        if self.deps.session_factory is None or job_id == 0:
            return None
        with self.deps.session_factory.create() as session:
            from videoforge.db.repositories.job_repo import ProductionTaskRepository

            repo = ProductionTaskRepository(session)
            task = repo.add_task(project_id=project_id, agent_name=agent_name,
                                 task_type=task_type, editing_job_id=job_id,
                                 input_payload=inputs, max_attempts=self.config.max_retries)
            task.status = status
            task.output_payload = output or {}
            task.error = error
            task.finished_at = _utc_now()
            session.commit()
            return task.id

    def _run_stage_with_retry(self, job_id: int, project_id: int, stage: str,
                              agent_name: str, task_inputs: dict[str, Any]) -> AgentResult | None:
        max_attempts = max(1, self.config.max_retries)
        task_id = self._record_task(job_id, project_id, stage, agent_name,
                                    task_type=stage, status="running", inputs=task_inputs)
        result: AgentResult | None = None
        for attempt in range(1, max_attempts + 1):
            self._mark_task_attempt(task_id, attempt)
            task = AgentTask(project_id=project_id, instruction=stage,
                             inputs=task_inputs, task_row_id=task_id)
            started = time.perf_counter()
            result = self.agent(agent_name).run(task)
            logger.info("stage attempt finished", stage=stage, attempt=attempt,
                        status=result.status, duration_ms=int((time.perf_counter() - started) * 1000))
            if result.status == "success":
                self._finish_task(task_id, "success", output=result.output, error="")
                return result
            if result.status == "skipped":
                self._finish_task(task_id, "skipped", output=result.output, error="")
                return result
            if attempt < max_attempts:
                self._mark_task_retry(task_id, result.error or "unknown error")
        self._finish_task(task_id, "failed", output=result.output if result else {},
                          error=(result.error if result else "unknown error"))
        return result

    # -- granular task updates ---------------------------------------------------
    def _mark_task_attempt(self, task_id: int | None, attempt: int) -> None:
        if task_id is None:
            return
        with self.deps.session_factory.create() as session:
            from videoforge.db.models.editing import ProductionTask

            task = session.get(ProductionTask, task_id)
            if task:
                task.attempt_count = attempt
                task.status = "running"
                if task.started_at is None:
                    task.started_at = _utc_now()
                session.commit()

    def _mark_task_retry(self, task_id: int | None, error: str) -> None:
        if task_id is None:
            return
        with self.deps.session_factory.create() as session:
            from videoforge.db.models.editing import ProductionTask

            task = session.get(ProductionTask, task_id)
            if task:
                task.status = "retrying"
                task.error = error[:2000]
                session.commit()

    def _finish_task(self, task_id: int | None, status: str, *,
                     output: dict[str, Any], error: str) -> None:
        if task_id is None:
            return
        with self.deps.session_factory.create() as session:
            from videoforge.db.models.editing import ProductionTask

            task = session.get(ProductionTask, task_id)
            if task:
                task.status = status
                task.output_payload = output
                task.error = error[:2000]
                task.finished_at = _utc_now()
                session.commit()

    def _reclaim_stale_tasks(self, job_id: int) -> None:
        """Mark tasks left ``running`` by an interrupted process as failed.

        Keeps task history honest instead of pretending a crash never
        happened; the stage is re-run during resume.
        """
        if self.deps.session_factory is None:
            return
        with self.deps.session_factory.create() as session:
            from sqlalchemy import select

            from videoforge.db.models.editing import ProductionTask

            rows = session.scalars(
                select(ProductionTask).where(
                    ProductionTask.editing_job_id == job_id,
                    ProductionTask.status.in_(["running", "retrying"]),
                )
            ).all()
            for row in rows:
                row.status = "failed"
                row.error = (row.error or "") + " [marked failed: interrupted run]"
            session.commit()

    def _update_job_checkpoint(self, job_id: int, outputs: dict[str, dict[str, Any]],
                               completed: int, total: int) -> None:
        if self.deps.session_factory is None or job_id == 0:
            return
        with self.deps.session_factory.create() as session:
            from videoforge.db.models.editing import EditingJob

            job = session.get(EditingJob, job_id)
            if job:
                job.checkpoint = {"completed_stages": sorted(outputs), "completed": completed}
                job.progress = round(completed / total * 100, 1)
                session.commit()

    def _finish_job(self, job_id: int, status: str, *, progress: float | None = None,
                    checkpoint: dict | None = None, error: str = "") -> None:
        if self.deps.session_factory is None or job_id == 0:
            return
        with self.deps.session_factory.create() as session:
            from videoforge.db.models.editing import EditingJob

            job = session.get(EditingJob, job_id)
            if job:
                job.status = status
                if progress is not None:
                    job.progress = progress
                if checkpoint is not None:
                    job.checkpoint = checkpoint
                job.error = error[:2000]
                job.finished_at = _utc_now()
                session.commit()


def route_script_id(outputs: dict[str, dict[str, Any]]) -> int | None:
    """Extract the script id threaded through the pipeline outputs."""
    script = outputs.get("script") or {}
    script_id = script.get("script_id")
    if script_id is None:
        raise NotFoundError(
            "Script stage produced no script_id; run the script stage first"
        )
    return int(script_id)
