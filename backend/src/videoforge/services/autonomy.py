"""Autonomous session engine (spec section 1): OBSERVE → PLAN → EXECUTE →
VERIFY → CORRECT → REMEMBER.

This is a bounded, auditable loop — NOT an unrestricted shell. Every session
is persisted to ``<data_dir>/autonomy/<session_id>.json`` with a typed step
log. Steps execute real tools via the service layer; failures are retried
with documented corrections, then the session stops with a clear diagnosis.

Permission classes and their gates:

* ``install``   — dependency installs happen ONLY through the dependency
                  manager with approved=true (see /api/dependencies/install).
* ``network``   — no step performs network I/O unless the session was created
                  with ``approved: ["network"]``.
* ``destructive`` — NEVER supported (no deletes outside project logs cache).
* ``external_publish`` — unsupported by design; the engine refuses.
* ``spend``     — unsupported (no paid calls anywhere in VIDEOFORGE).

Goals are deterministic templates — "autonomy" here means the loop drives
real verification and correction, not that the model improvises unchecked.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import ValidationError, VideoForgeError
from videoforge.core.logging import get_logger
from videoforge.services import dependency_manager as deps
from videoforge.services.project_layout import ensure_project_layout, project_root

logger = get_logger(__name__)

ALLOWED_GOALS = ("reference_study",)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sessions_dir(config: AppConfig) -> Path:
    path = config.resolved_data_dir() / "autonomy"
    path.mkdir(parents=True, exist_ok=True)
    return path


def session_path(config: AppConfig, session_id: str) -> Path:
    if not session_id.replace("-", "").isalnum():
        raise ValidationError("invalid session id")
    return _sessions_dir(config) / f"{session_id}.json"


class AutonomySession:
    def __init__(self, config: AppConfig, state: dict[str, Any]):
        self.config = config
        self.state = state

    @property
    def id(self) -> str:
        return self.state["id"]

    def save(self) -> None:
        session_path(self.config, self.id).write_text(
            json.dumps(self.state, indent=2), encoding="utf-8")

    def log_step(self, phase: str, name: str, outcome: str, detail: dict[str, Any] | None = None) -> None:
        self.state["steps"].append({
            "phase": phase, "name": name, "outcome": outcome,
            "detail": detail or {}, "ts": _now(),
        })
        self.save()

    def require_approval(self, capability: str, approved: list[str]) -> None:
        if capability not in approved:
            raise VideoForgeError(
                f"step requires approved capability {capability!r}; "
                f"session was created with approved={approved}")


def start_session(config: AppConfig, *, goal: str, params: dict[str, Any],
                  approved: list[str] | None = None) -> dict[str, Any]:
    approved = list(approved or [])
    if goal not in ALLOWED_GOALS:
        raise ValidationError(f"unsupported goal {goal!r}; supported: {ALLOWED_GOALS}")
    state = {
        "id": uuid.uuid4().hex[:12],
        "goal": goal,
        "params": params,
        "approved": approved,
        "status": "running",
        "current_phase": "OBSERVE",
        "created_at": _now(),
        "steps": [],
        "error": None,
    }
    session = AutonomySession(config, state)
    session.save()
    try:
        _run_goal(session)
    except Exception as exc:
        session.state["status"] = "failed"
        session.state["error"] = f"{exc.__class__.__name__}: {exc}"
        session.log_step("REMEMBER", "failure", "failed", {"error": session.state["error"]})
        session.save()
    return session.state


def get_session(config: AppConfig, session_id: str) -> dict[str, Any]:
    path = session_path(config, session_id)
    if not path.is_file():
        raise ValidationError(f"autonomy session {session_id!r} not found")
    return json.loads(path.read_text(encoding="utf-8"))


def _run_goal(session: AutonomySession) -> None:
    config = session.config
    if session.state["goal"] == "reference_study":
        project_id = int(session.state["params"].get("project_id") or 0)
        reference = str(session.state["params"].get("reference") or "")
        if not project_id or not reference:
            raise ValidationError("params.project_id and params.reference are required")
        s, p = session, session.state

        # OBSERVE
        session.state["current_phase"] = "OBSERVE"
        layout = ensure_project_layout(config.resolved_data_dir(), project_id)
        session.log_step("OBSERVE", "inspect_project", "ok", {"layout": layout})
        tools = deps.check_tools(config, ["ffmpeg", "ffprobe", "faster-whisper", "manim", "blender"])
        missing = [t for t, info in tools["tools"].items() if info.get("status") not in ("available",)]
        session.log_step("OBSERVE", "check_dependencies", "ok" if not missing else "degraded",
                         {"missing_or_unavailable": missing})

        # PLAN (deterministic template)
        session.state["current_phase"] = "PLAN"
        plan = ["analyze_reference", "generate_style", "verify_artifacts"]
        session.log_step("PLAN", "plan_reference_study", "ok", {"steps": plan})

        # EXECUTE: analysis (with one documented correction: model fallback)
        session.state["current_phase"] = "EXECUTE"
        from videoforge.services.reference_analysis import analyze_reference

        whisper_model = str(session.state["params"].get("whisper_model") or "tiny")
        analysis = None
        for attempt, model in enumerate((whisper_model, "tiny"), start=1):
            try:
                analysis = analyze_reference(config, project_id, reference, whisper_model=model)
                session.log_step("EXECUTE", "analyze_reference", "ok",
                                 {"attempt": attempt, "whisper_model": model,
                                  "analysis_json": analysis.get("analysis_json")})
                break
            except Exception as exc:
                session.log_step("EXECUTE", "analyze_reference", "retry" if attempt == 1 else "failed",
                                 {"model": model, "error": f"{exc.__class__.__name__}: {exc}"})
                if attempt == 2:
                    raise
        assert analysis is not None

        # EXECUTE: style generation
        from videoforge.services.style_service import generate_style_from_analysis

        style = generate_style_from_analysis(
            config, project_id, analysis,
            name=str(session.state["params"].get("style_name") or ""))
        if "skipped" in style:
            session.log_step("EXECUTE", "generate_style", "skipped",
                             {"reason": style["skipped"], "style_dir": style.get("style_dir")})
        else:
            session.log_step("EXECUTE", "generate_style", "ok", {"files": style["files"]})

        # VERIFY
        session.state["current_phase"] = "VERIFY"
        verification = _verify_reference_artifacts(config, project_id, analysis, style)
        failed = [k for k, v in verification.items() if v.get("ok") is False]
        session.log_step("VERIFY", "verify_artifacts", "ok" if not failed else "failed",
                         {"checks": verification})

        # REMEMBER
        session.state["current_phase"] = "REMEMBER"
        memory = _remember(config, project_id,
                           f"reference_study: analysed {Path(reference).name}; "
                           f"style generated at {style['style_dir']}")
        session.log_step("REMEMBER", "remember", "ok", {"memory_file": memory})

        session.state["status"] = "completed" if not failed else "failed"
        session.state["current_phase"] = "DONE"
        session.state["error"] = None if not failed else f"verification failed: {failed}"
        session.save()


def _verify_reference_artifacts(config: AppConfig, project_id: int,
                                analysis: dict[str, Any], style: dict[str, Any]) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    analysis_path = Path(analysis.get("analysis_json", ""))
    checks["analysis_json_exists"] = {"ok": analysis_path.is_file(), "path": str(analysis_path)}
    try:
        json.loads(analysis_path.read_text(encoding="utf-8"))
        checks["analysis_json_valid"] = {"ok": True}
    except Exception as exc:
        checks["analysis_json_valid"] = {"ok": False, "error": str(exc)}
    frames = analysis.get("frames_extracted") or []
    checks["frames_present"] = {"ok": len(frames) > 0, "count": len(frames)}
    style_dir = Path(style.get("style_dir", ""))
    style_files = {f.name for f in style_dir.glob("*")} if style_dir.is_dir() else set()
    required = {"STYLE_GUIDE.md", "style_profile.json", "animation_rules.json",
                "audio_profile.json", "typography.json", "transition_library.json"}
    missing = sorted(required - style_files)
    checks["style_files"] = {"ok": not missing, "missing": missing}
    try:
        json.loads((style_dir / "style_profile.json").read_text(encoding="utf-8"))
        checks["style_profile_valid"] = {"ok": True}
    except Exception as exc:
        checks["style_profile_valid"] = {"ok": False, "error": str(exc)}
    return checks


def _remember(config: AppConfig, project_id: int, note: str) -> str:
    root = project_root(config.resolved_data_dir(), project_id)
    root.mkdir(parents=True, exist_ok=True)
    memory = root / "MEMORY.md"
    stamp = _now()
    with memory.open("a", encoding="utf-8") as handle:
        if memory.stat().st_size == 0:
            handle.write("# VIDEOFORGE project memory\n\n")
        handle.write(f"- {stamp} — {note}\n")
    return str(memory)
