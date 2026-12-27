"""Creative-engine skills: Manim (2D mathematical/engineering animation) and
Blender (3D scenes), usable for original, code-generated visuals.

Safety posture is identical to the FFmpeg bindings: the AI never crafts
operating-system commands. It produces a scene/script file and a structured
payload; the executor invokes one allow-listed binary with an argv list and
no shell. Both engines fail closed with a clear message when the binary is
not installed.

Note on generated code: Manim/Blender scene files are Python executed by
their interpreters. That is the point of these skills (same trust model as
running agent-written project code under the execution policy). Scene
content is *not* inspected; only the executable is allow-listed. Treat
agent-generated scenes with the same review expectations as agent-generated
project code.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.logging import get_logger
from videoforge.skills.base import Skill, SkillContext, SkillResult
from videoforge.skills.executor import ToolExecutor
from videoforge.skills.permissions import PermissionPolicy

logger = get_logger(__name__)

_SCENE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _executor(config: AppConfig) -> ToolExecutor:
    return ToolExecutor(config, PermissionPolicy())


def _resolve_manim(config: AppConfig) -> str | None:
    configured = config.manim_bin
    if shutil.which(configured) or Path(configured).is_file():
        return configured
    # pip console script next to the running interpreter
    candidate = Path(sys.executable).parent / "manim"
    return str(candidate) if candidate.is_file() else None


def _resolve_blender(config: AppConfig) -> str | None:
    configured = config.blender_bin
    if shutil.which(configured) or Path(configured).is_file():
        return configured
    return None


class ManimRenderSkill(Skill):
    skill_id = "manim.render"
    name = "Manim Community render"
    description = (
        "Render a Manim Community scene file to MP4 (educational mathematics, "
        "circuits, block diagrams, signal flow). Payload: "
        "{scene_path, scene_name, quality?: 'l'|'m'|'h'}."
    )
    skill_type = "creative"
    permissions = ["manim"]
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        scene_path = payload.get("scene_path")
        scene_name = payload.get("scene_name")
        quality = str(payload.get("quality") or "l").lower()
        if not scene_path or not scene_name:
            return SkillResult.failed(error="payload.scene_path and payload.scene_name are required",
                                      skill_id=self.skill_id)
        target = Path(str(scene_path))
        if not target.is_file() or target.suffix != ".py":
            return SkillResult.failed(error=f"scene_path must be an existing .py file: {target}",
                                      skill_id=self.skill_id)
        if not _SCENE_NAME.match(str(scene_name)):
            return SkillResult.failed(error="scene_name must be a valid Python identifier",
                                      skill_id=self.skill_id)
        if quality not in ("l", "m", "h"):
            return SkillResult.failed(error="quality must be 'l', 'm' or 'h'", skill_id=self.skill_id)
        manim = _resolve_manim(context.config)
        if manim is None:
            return SkillResult.failed(
                error="manim is not installed (pip install manim); skill is disabled until present",
                skill_id=self.skill_id,
            )
        media_dir = context.work_dir / "manim_media"
        result = _executor(context.config).run(
            [manim, f"-q{quality}", str(target), str(scene_name), "--media_dir", str(media_dir)],
            timeout=900,
        )
        if not result.ok:
            return SkillResult.failed(error=result.stderr[-800:] or "manim render failed",
                                      skill_id=self.skill_id)
        artifact = None
        for mp4 in sorted(media_dir.rglob("*.mp4")):
            if artifact is None or mp4.stat().st_mtime > artifact.stat().st_mtime:
                artifact = mp4
        return SkillResult.ok(
            output={"artifact": str(artifact) if artifact else None,
                    "stderr_tail": result.stderr[-400:]},
            artifacts=[str(artifact)] if artifact else [],
            skill_id=self.skill_id,
        )


class BlenderRenderSkill(Skill):
    skill_id = "blender.render"
    name = "Blender headless render"
    description = (
        "Run Blender in background mode with a Python scene script (3D "
        "engineering models, exploded views, camera moves). Payload: "
        "{script_path, blend_path?}."
    )
    skill_type = "creative"
    permissions = ["blender"]
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        script_path = payload.get("script_path")
        blend_path = payload.get("blend_path")
        if not script_path:
            return SkillResult.failed(error="payload.script_path is required", skill_id=self.skill_id)
        script = Path(str(script_path))
        if not script.is_file() or script.suffix != ".py":
            return SkillResult.failed(error=f"script_path must be an existing .py file: {script}",
                                      skill_id=self.skill_id)
        args = [_resolve_blender(context.config) or "blender", "-b"]
        if blend_path is not None:
            blend = Path(str(blend_path))
            if not blend.is_file() or blend.suffix != ".blend":
                return SkillResult.failed(error=f"blend_path must be an existing .blend file: {blend}",
                                          skill_id=self.skill_id)
            args.append(str(blend))
        if shutil.which(str(args[0])) is None and not Path(str(args[0])).is_file():
            return SkillResult.failed(
                error="blender is not installed; set VIDEOFORGE_BLENDER_BIN or install Blender",
                skill_id=self.skill_id,
            )
        args += ["--python", str(script), "--python-exit-code", "1"]
        result = _executor(context.config).run(
            args,
            timeout=context.config.blender_timeout_seconds,
        )
        if not result.ok:
            return SkillResult.failed(error=result.stderr[-800:] or "blender render failed",
                                      skill_id=self.skill_id)
        rendered = []
        for pattern in ("*.png", "*.jpg", "*.mp4", "*.exr"):
            rendered.extend(context.work_dir.rglob(pattern))
        return SkillResult.ok(
            output={"stdout_tail": result.stdout[-400:],
                    "artifacts": [str(p) for p in rendered]},
            artifacts=[str(p) for p in rendered],
            skill_id=self.skill_id,
        )


def register_creative_skills(registry: Any) -> None:
    registry.register(ManimRenderSkill())
    registry.register(BlenderRenderSkill())
