"""Scene assembly service (spec sections 8/10/13).

Takes an ordered list of rendered scene clips (any resolution/fps/duration),
normalises each to its planned duration (scale 1920x1080, 30 fps, freeze-pad
the tail, hard-trim the head), concatenates them, muxes the narration track and
subtitles, then runs the QA pass and writes a full assembly manifest into the
project's logs/. Nothing here is simulated — every stage is ffmpeg/ffprobe on
real files, and the final report carries ffprobe-verified facts.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import ValidationError, VideoForgeError
from videoforge.core.logging import get_logger
from videoforge.services.audio_pipeline import assemble, ffprobe_duration, normalize_scene_clip, qa_report
from videoforge.services.project_layout import project_root

logger = get_logger(__name__)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assemble_project_video(config: AppConfig, project_id: int, *,
                           scenes: list[dict[str, Any]],
                           clips: dict[str, str],
                           narration: str,
                           output_name: str = "final.mp4",
                           srt: str | None = None,
                           engine_map: dict[str, str] | None = None,
                           overrides: dict[str, str] | None = None) -> dict[str, Any]:
    """Normalise + concatenate scene clips and mux narration/subtitles.

    scenes:    ordered plan, each with at least id/duration (from plan_scenes)
    clips:     {scene_id: absolute path to a rendered clip}
    narration: absolute path to the narration audio
    engine_map: {scene_id: engine that produced the clip} for the manifest
    overrides:  {scene_id: human-readable reason a router suggestion was not used}
    """
    if not scenes:
        raise ValidationError("no scenes supplied")
    narration_path = Path(narration).expanduser().resolve()
    if not narration_path.is_file():
        raise ValidationError(f"narration not found: {narration_path}")
    srt_path = Path(srt).expanduser().resolve() if srt else None

    root = project_root(config.resolved_data_dir(), project_id)
    if not root.is_dir():
        raise VideoForgeError(f"project layout missing at {root}; bootstrap the project first")
    norm_dir = root / "scenes" / "normalized"
    norm_dir.mkdir(parents=True, exist_ok=True)
    exports = root / "exports"
    exports.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    manifest_scenes: list[dict[str, Any]] = []
    total_seconds = 0.0
    for index, scene in enumerate(scenes, start=1):
        scene_id = str(scene.get("id") or f"scene-{index:02d}")
        target = float(scene.get("duration") or 0.0)
        if target <= 0:
            raise ValidationError(f"scene {scene_id} has no positive duration")
        src_path = clips.get(scene_id)
        if not src_path:
            raise ValidationError(f"no clip supplied for {scene_id}")
        src = Path(src_path).expanduser().resolve()
        if not src.is_file():
            raise ValidationError(f"clip for {scene_id} not found: {src}")
        source_duration = ffprobe_duration(src)
        normalized = normalize_scene_clip(config, src, norm_dir / f"{scene_id}.mp4",
                                          clip_seconds=target)
        normalized_duration = ffprobe_duration(normalized)
        if normalized_duration is None or normalized_duration <= 0:
            raise VideoForgeError(f"normalised clip for {scene_id} is unreadable by ffprobe")
        total_seconds += target
        manifest_scenes.append({
            "id": scene_id,
            "order": index,
            "title": str(scene.get("title", ""))[:120],
            "narration": str(scene.get("narration", "")),
            "target_duration_seconds": round(target, 3),
            "source": str(src),
            "source_duration_seconds": source_duration,
            "engine": (engine_map or {}).get(scene_id, "unknown"),
            "router_override_reason": (overrides or {}).get(scene_id),
            "normalized": str(normalized),
            "normalized_duration_seconds": round(normalized_duration, 3),
        })
        logger.info("scene normalised", project_id=project_id, scene=scene_id,
                    seconds=round(normalized_duration, 3))

    dest = exports / output_name
    parts = [Path(s["normalized"]) for s in manifest_scenes]
    assemble(config, parts, narration_path, srt_path, dest, total_seconds=total_seconds)

    final_duration = ffprobe_duration(dest)
    if final_duration is None or final_duration <= 0:
        raise VideoForgeError(f"assembled video {dest} is unreadable by ffprobe")

    qa = qa_report(config, dest, project_id=project_id, scenes=scenes,
                   transcript={"segments": [{"start": s.get("start"), "end": s.get("end")}
                                            for s in scenes]})
    elapsed = round(time.perf_counter() - started, 2)
    manifest = {
        "project_id": project_id,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "output": str(dest),
        "output_sha256": _sha256(dest),
        "output_duration_seconds": round(final_duration, 3),
        "planned_duration_seconds": round(total_seconds, 3),
        "narration": str(narration_path),
        "subtitles": str(srt_path) if srt_path else None,
        "scenes": manifest_scenes,
        "engine_summary": _engine_summary(manifest_scenes),
        "assembly_seconds_wall": elapsed,
        "qa": qa,
    }
    logs = root / "logs"
    logs.mkdir(exist_ok=True)
    manifest_path = logs / "assembly_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    logger.info("assembly complete", project_id=project_id, output=str(dest),
                seconds=round(final_duration, 3))
    return manifest


def _engine_summary(manifest_scenes: list[dict[str, Any]]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for scene in manifest_scenes:
        summary[scene["engine"]] = summary.get(scene["engine"], 0) + 1
    return summary
