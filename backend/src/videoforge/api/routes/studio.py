"""Autonomous Studio routes (sections 1–11): project bootstrap, dependency
manager, reference analysis, style generation/presets, scene routing,
HyperFrames rendering and the autonomy loop. Localhost/personal use only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from videoforge.api.deps import ServicesDep, SessionDep
from videoforge.core.exceptions import NotFoundError, ValidationError, VideoForgeError
from videoforge.services import dependency_manager as deps
from videoforge.services import autonomy, audio_pipeline, scene_router
from videoforge.services.hyperframes_service import render_scene
from videoforge.services.project_layout import ensure_project_layout, project_root
from videoforge.services import style_service

router = APIRouter(tags=["studio"])


def _fail(exc: Exception) -> HTTPException:
    if isinstance(exc, ValidationError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, deps.InstallNotApproved):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, VideoForgeError):
        return HTTPException(status_code=502, detail=str(exc))
    return HTTPException(status_code=500, detail=f"{exc.__class__.__name__}: {exc}")


# --- 2. project auto-initialisation -------------------------------------------

@router.post("/projects/{project_id}/bootstrap")
def bootstrap_project(project_id: int, services: ServicesDep, session: SessionDep) -> dict[str, Any]:
    """Create (idempotently) the full project folder layout + manifest."""
    from videoforge.db.models.project import Project

    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    try:
        return ensure_project_layout(
            services.config.resolved_data_dir(), project_id,
            name=project.name, topic=project.topic,
            settings=dict(project.settings or {}))
    except Exception as exc:
        raise _fail(exc)


# --- 3. dependency manager ------------------------------------------------------

class VerifyRequest(BaseModel):
    tools: list[str] | None = None


class InstallRequest(BaseModel):
    tools: list[str]
    approved: bool = False
    allow_large: bool = False


class UninstallRequest(BaseModel):
    tools: list[str]
    approved: bool = False


@router.get("/dependencies")
def list_dependencies(services: ServicesDep) -> dict[str, Any]:
    return deps.load_state(services.config)


@router.post("/dependencies/verify")
def verify_dependencies(payload: VerifyRequest, services: ServicesDep) -> dict[str, Any]:
    try:
        return deps.check_tools(services.config, payload.tools)
    except Exception as exc:
        raise _fail(exc)


@router.post("/dependencies/install")
def install_dependencies(payload: InstallRequest, services: ServicesDep) -> dict[str, Any]:
    try:
        return deps.install_tools(services.config, payload.tools,
                                  approved=payload.approved, allow_large=payload.allow_large)
    except Exception as exc:
        raise _fail(exc)


@router.post("/dependencies/uninstall")
def uninstall_dependencies(payload: UninstallRequest, services: ServicesDep) -> dict[str, Any]:
    try:
        return deps.uninstall_tools(services.config, payload.tools, approved=payload.approved)
    except Exception as exc:
        raise _fail(exc)


# --- 4 + 5. reference analysis & style -------------------------------------------

class AnalyzeRequest(BaseModel):
    reference: str
    whisper_model: str = "tiny"


@router.post("/projects/{project_id}/references/analyze")
def analyze_reference(project_id: int, payload: AnalyzeRequest,
                      services: ServicesDep, session: SessionDep) -> dict[str, Any]:
    from videoforge.db.models.project import Project

    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="project not found")
    try:
        from videoforge.services.reference_analysis import analyze_reference as run_analysis

        ensure_project_layout(services.config.resolved_data_dir(), project_id)
        return run_analysis(services.config, project_id, payload.reference,
                            whisper_model=payload.whisper_model)
    except Exception as exc:
        raise _fail(exc)


@router.get("/projects/{project_id}/style")
def style_status(project_id: int, services: ServicesDep) -> dict[str, Any]:
    return style_service.style_status(services.config, project_id)


class StyleGenerateRequest(BaseModel):
    reference_analysis: str | None = None  # path to *.analysis.json; default: newest in project
    name: str = ""
    force: bool = False  # explicit opt-in required to regenerate an approved/user-edited style


@router.post("/projects/{project_id}/style/generate")
def style_generate(project_id: int, payload: StyleGenerateRequest,
                   services: ServicesDep) -> dict[str, Any]:
    try:
        analysis_path = None
        if payload.reference_analysis:
            analysis_path = Path(payload.reference_analysis).expanduser().resolve()
            if not analysis_path.is_file():
                raise ValidationError(f"analysis file not found: {analysis_path}")
        else:
            ref_dir = project_root(services.config.resolved_data_dir(), project_id) / "references"
            candidates = sorted(ref_dir.glob("*.analysis.json"),
                                key=lambda p: p.stat().st_mtime) if ref_dir.is_dir() else []
            if not candidates:
                raise ValidationError(
                    "no reference analysis found; run /api/projects/{id}/references/analyze first")
            analysis_path = candidates[-1]
        analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
        return style_service.generate_style_from_analysis(
            services.config, project_id, analysis, name=payload.name, force=payload.force)
    except Exception as exc:
        raise _fail(exc)


@router.post("/projects/{project_id}/style/approve")
def style_approve(project_id: int, services: ServicesDep, session: SessionDep) -> dict[str, Any]:
    try:
        return style_service.approve_style(services.config, project_id,
                                           services.session_factory)
    except Exception as exc:
        raise _fail(exc)


class PresetSaveRequest(BaseModel):
    project_id: int
    name: str


@router.post("/styles/presets/save")
def presets_save(payload: PresetSaveRequest, services: ServicesDep) -> dict[str, Any]:
    try:
        return style_service.save_preset(services.config, payload.project_id, payload.name)
    except Exception as exc:
        raise _fail(exc)


@router.get("/styles/presets")
def presets_list(services: ServicesDep) -> list[dict[str, Any]]:
    return style_service.list_presets(services.config)


class PresetApplyRequest(BaseModel):
    preset: str
    force: bool = False


@router.post("/projects/{project_id}/style/apply")
def presets_apply(project_id: int, payload: PresetApplyRequest,
                  services: ServicesDep) -> dict[str, Any]:
    try:
        return style_service.apply_preset(services.config, project_id,
                                          payload.preset, force=payload.force)
    except Exception as exc:
        raise _fail(exc)


# --- 9. scene router --------------------------------------------------------------

class SceneRouteRequest(BaseModel):
    scenes: list[dict[str, Any]]


@router.post("/scenes/route")
def scenes_route(payload: SceneRouteRequest, services: ServicesDep) -> dict[str, Any]:
    try:
        return scene_router.route_scenes(services.config, payload.scenes)
    except Exception as exc:
        raise _fail(exc)


# --- 7. HyperFrames ----------------------------------------------------------------

class HyperFramesRenderRequest(BaseModel):
    project_id: int
    spec: dict[str, Any]
    render: bool = True


@router.post("/hyperframes/render")
def hyperframes_render(payload: HyperFramesRenderRequest,
                       services: ServicesDep) -> dict[str, Any]:
    try:
        return render_scene(services.config, payload.project_id, payload.spec,
                            render=payload.render)
    except Exception as exc:
        report = getattr(exc, "report", None)
        if report is not None:
            raise HTTPException(status_code=502, detail={"error": str(exc), "report": report})
        raise _fail(exc)


# --- 1. autonomy engine ------------------------------------------------------------

class AutonomyStartRequest(BaseModel):
    goal: str
    params: dict[str, Any] = Field(default_factory=dict)
    approved: list[str] = Field(default_factory=list)


@router.post("/autonomy/sessions")
def autonomy_start(payload: AutonomyStartRequest, services: ServicesDep) -> dict[str, Any]:
    try:
        return autonomy.start_session(services.config, goal=payload.goal,
                                      params=payload.params, approved=payload.approved)
    except Exception as exc:
        raise _fail(exc)


@router.get("/autonomy/sessions/{session_id}")
def autonomy_get(session_id: str, services: ServicesDep) -> dict[str, Any]:
    try:
        return autonomy.get_session(services.config, session_id)
    except Exception as exc:
        raise _fail(exc)


# --- 6. skill catalogue (.agents/skills/*/SKILL.md) --------------------------------

@router.get("/agent-skills")
def agent_skills() -> list[dict[str, Any]]:
    here = Path(__file__).resolve()
    candidates = [here.parents[5] / ".agents" / "skills",   # repo root
                  here.parents[4] / ".agents" / "skills"]   # backend dir (legacy)
    root = next((c for c in candidates if c.is_dir()), candidates[0])
    skills: list[dict[str, Any]] = []
    if not root.is_dir():
        return skills
    for skill_dir in sorted(root.iterdir()):
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.is_file():
            continue
        text = skill_md.read_text(encoding="utf-8")
        description = ""
        for line in text.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                description = stripped[:200]
                break
        skills.append({"name": skill_dir.name, "path": str(skill_md),
                       "description": description,
                       "bytes": skill_md.stat().st_size})
    return skills


# --- 8B. audio-first pipeline (MODE A) --------------------------------------------

class FromAudioRequest(BaseModel):
    project_id: int
    audio_path: str
    title: str = "Untitled explainer"
    whisper_model: str = "tiny"


@router.post("/pipeline/from-audio")
def pipeline_from_audio(payload: FromAudioRequest, services: ServicesDep,
                        session: SessionDep) -> dict[str, Any]:
    """MODE A: user-supplied narration → full assembly. Synchronous; the
    worker/background path should be used for long jobs in production."""
    from videoforge.db.models.project import Project

    project = session.get(Project, payload.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    try:
        ensure_project_layout(services.config.resolved_data_dir(), payload.project_id)
        audio = audio_pipeline.import_audio(services.config, payload.project_id, payload.audio_path)
        transcript = audio_pipeline.transcribe(audio, model_size=payload.whisper_model)
        duration = audio_pipeline.ffprobe_duration(audio) or 0.0
        srt = audio_pipeline.write_srt(
            transcript["segments"],
            project_root(services.config.resolved_data_dir(), payload.project_id) / "subtitles" / "narration.srt")
        scenes = audio_pipeline.plan_scenes(transcript["segments"], duration)
        routes = scene_router.route_scenes(services.config, scenes)["routes"]
        return {
            "project_id": payload.project_id,
            "audio": str(audio),
            "duration_seconds": duration,
            "transcript": transcript,
            "srt": str(srt),
            "scenes": scenes,
            "routes": routes,
            "note": "Run the renderer + assembly stage to produce the final MP4 (see run script).",
        }
    except Exception as exc:
        raise _fail(exc)


# --- assembly & QA -----------------------------------------------------------------

@router.get("/projects/{project_id}/scene-clips")
def scene_clips(project_id: int, services: ServicesDep) -> dict[str, Any]:
    """List rendered clips (ffprobe-verified) in the project's scenes/ dir."""
    from videoforge.services.hyperframes_service import ffprobe_duration

    root = project_root(services.config.resolved_data_dir(), project_id)
    folder = root / "scenes"
    clips: list[dict[str, Any]] = []
    if folder.is_dir():
        for path in sorted(folder.glob("*.mp4")):
            clips.append({"name": path.name, "path": str(path),
                          "duration_seconds": ffprobe_duration(path)})
    return {"project_id": project_id, "clips": clips}


@router.get("/projects/{project_id}/qa-report")
def qa_report_get(project_id: int, services: ServicesDep) -> dict[str, Any]:
    """Return the persisted assembly manifest / QA report, 404 if absent."""
    root = project_root(services.config.resolved_data_dir(), project_id)
    manifest = root / "logs" / "assembly_manifest.json"
    if manifest.is_file():
        return json.loads(manifest.read_text(encoding="utf-8"))
    qa = root / "logs" / "qa_report.json"
    if qa.is_file():
        return json.loads(qa.read_text(encoding="utf-8"))
    raise HTTPException(status_code=404, detail="no assembly/QA report yet; assemble a video first")


class AssembleRequest(BaseModel):
    audio_path: str | None = None        # default: project audio/narration.wav
    clips: dict[str, str] | None = None  # scene_id -> clip path; default: auto-map ordered *.mp4
    output_name: str = "final.mp4"
    engine_map: dict[str, str] | None = None
    overrides: dict[str, str] | None = None
    whisper_model: str = "tiny"
    srt: str | None = None


@router.post("/projects/{project_id}/assemble")
def assemble_endpoint(project_id: int, payload: AssembleRequest,
                      services: ServicesDep, session: SessionDep) -> dict[str, Any]:
    """Re-derive the audio-first plan, normalise + assemble the final MP4."""
    from videoforge.db.models.project import Project
    from videoforge.services import assembly as assembly_service

    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    ensure_project_layout(services.config.resolved_data_dir(), project_id)
    root = project_root(services.config.resolved_data_dir(), project_id)
    narration = Path(payload.audio_path).expanduser().resolve() if payload.audio_path \
        else root / "audio" / "narration.wav"
    if not narration.is_file():
        raise HTTPException(status_code=422,
                            detail=f"narration not found at {narration}; run the from-audio pipeline first")
    try:
        transcript = audio_pipeline.transcribe(narration, model_size=payload.whisper_model)
        duration = audio_pipeline.ffprobe_duration(narration) or 0.0
        scenes = audio_pipeline.plan_scenes(transcript["segments"], duration)
        clips = payload.clips
        if clips is None:
            # Deterministic auto-map: equation-kind scenes draw from manim_* clips
            # (in order), the rest from the remaining clips (in order). Refuses to
            # guess when the counts don't line up — pass clips explicitly then.
            found = [p for p in sorted((root / "scenes").glob("*.mp4"))]
            manim_pool = [p for p in found if p.name.startswith("manim_")]
            other_pool = [p for p in found if not p.name.startswith("manim_")]
            need_manim = sum(1 for s in scenes if s.get("kind") == "equation")
            if need_manim > len(manim_pool) or len(scenes) - need_manim > len(other_pool):
                raise ValidationError(
                    f"auto-mapping impossible: {need_manim} equation-kind scenes vs "
                    f"{len(manim_pool)} manim_* clips and {len(scenes) - need_manim} other scenes vs "
                    f"{len(other_pool)} non-manim clips in {root / 'scenes'}; pass clips explicitly")
            clips, mi, oi = {}, 0, 0
            engine_map = dict(payload.engine_map or {})
            for scene in scenes:
                if scene.get("kind") == "equation":
                    clip = manim_pool[mi]; mi += 1
                else:
                    clip = other_pool[oi]; oi += 1
                clips[scene["id"]] = str(clip)
                if scene["id"] not in engine_map:
                    if clip.name.startswith("manim_"):
                        engine_map[scene["id"]] = "manim"
                    elif clip.name.startswith("blender_"):
                        engine_map[scene["id"]] = "blender"
                    elif clip.name.startswith("hf_"):
                        engine_map[scene["id"]] = "hyperframes"
            payload.engine_map = engine_map
        srt = Path(payload.srt).expanduser().resolve() if payload.srt \
            else (root / "subtitles" / "narration.srt")
        result = assembly_service.assemble_project_video(
            services.config, project_id, scenes=scenes, clips=clips,
            narration=str(narration), srt=str(srt) if srt.is_file() else None,
            output_name=payload.output_name,
            engine_map=payload.engine_map, overrides=payload.overrides)
        # Register the artifact so it shows up in the Export Centre like any
        # other export (format/resolution/size/checksum from the manifest).
        try:
            from videoforge.db.models.editing import Export

            out_path = Path(result["output"])
            export = Export(project_id=project_id, editing_job_id=None,
                            file_path=str(out_path), format="mp4",
                            resolution="1080p",
                            file_size_bytes=out_path.stat().st_size if out_path.is_file() else 0,
                            duration_seconds=float(result["output_duration_seconds"]),
                            checksum=str(result.get("output_sha256", ""))[:128],
                            status="success")
            session.add(export)
            session.commit()
            result["export_id"] = export.id
        except Exception:  # export registration must not mask a good render
            result["export_registration_error"] = "assembly succeeded; export row not persisted"
        return result
    except Exception as exc:
        raise _fail(exc)
