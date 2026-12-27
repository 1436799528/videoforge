"""FFmpeg tool bindings (section D, E).

These skills wrap a small, deliberate set of FFmpeg operations. The AI never
crafts arbitrary shell commands: the agents assemble argument lists in code,
the executor enforces the allow-list, and the AI is not involved in choosing
the executable.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.logging import get_logger
from videoforge.skills.base import Skill, SkillContext, SkillResult
from videoforge.skills.executor import ToolExecutor
from videoforge.skills.permissions import PermissionPolicy

logger = get_logger(__name__)


def resolve_binary(config: AppConfig, name: str) -> str | None:
    """Resolve a media binary, preferring PATH then the imageio-ffmpeg bundle.

    Returns ``None`` when unavailable; callers decide how to degrade.
    """
    configured = {
        "ffmpeg": config.ffmpeg_bin,
        "ffprobe": config.ffprobe_bin,
        "piper": config.piper_bin,
    }.get(name, name)
    if shutil.which(configured):
        return configured
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg

            bundled = imageio_ffmpeg.get_ffmpeg_exe()
            if bundled and Path(bundled).is_file():
                return bundled
        except Exception:  # pragma: no cover - optional dependency
            return None
    return None


def ffmpeg_available(config: AppConfig) -> bool:
    return resolve_binary(config, "ffmpeg") is not None


def _parse_ffmpeg_stderr_for_info(stderr: str) -> dict[str, Any]:
    """Extract duration/stream data from ``ffmpeg -i`` output (ffprobe fallback)."""
    info: dict[str, Any] = {"duration_seconds": 0.0, "width": 0, "height": 0, "streams": []}
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if m:
        hours, minutes, seconds = int(m.group(1)), int(m.group(2)), float(m.group(3))
        info["duration_seconds"] = hours * 3600 + minutes * 60 + seconds
    video = re.search(r"Stream #\d+:\d+.*?Video:.*?(\d{2,5})x(\d{2,5})", stderr)
    if video:
        info["width"] = int(video.group(1))
        info["height"] = int(video.group(2))
        info["streams"].append("video")
    if re.search(r"Stream #\d+:\d+.*?Audio:", stderr):
        info["streams"].append("audio")
    return info


@dataclass
class ProbeResult:
    duration_seconds: float
    width: int
    height: int
    streams: list[str]
    raw: str = ""


class FFmpegProbeSkill(Skill):
    skill_id = "ffmpeg.probe"
    name = "FFprobe / FFmpeg inspection"
    description = "Read duration, resolution and stream layout of a media file."
    skill_type = "ffmpeg"
    permissions = ["ffmpeg", "ffprobe"]
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        path = payload.get("path")
        if not path:
            return SkillResult.failed(error="payload.path is required", skill_id=self.skill_id)
        target = Path(path)
        if not target.is_file():
            return SkillResult.failed(error=f"file not found: {target}", skill_id=self.skill_id)

        config = context.config
        executor = _executor(config)
        ffprobe = resolve_binary(config, "ffprobe")
        if ffprobe:
            result = executor.run(
                [
                    ffprobe, "-v", "error", "-print_format", "json",
                    "-show_format", "-show_streams", str(target),
                ],
                timeout=60,
            )
            if result.ok and result.stdout:
                import json

                try:
                    data = json.loads(result.stdout)
                except json.JSONDecodeError:
                    data = {}
                duration = 0.0
                try:
                    duration = float(data.get("format", {}).get("duration", 0.0) or 0.0)
                except (TypeError, ValueError):
                    duration = 0.0
                width = height = 0
                streams: list[str] = []
                for stream in data.get("streams", []):
                    codec_type = stream.get("codec_type")
                    if codec_type == "video":
                        width = int(stream.get("width") or 0)
                        height = int(stream.get("height") or 0)
                        streams.append("video")
                    elif codec_type == "audio":
                        streams.append("audio")
                return SkillResult.ok(
                    output={"duration_seconds": duration, "width": width,
                            "height": height, "streams": streams},
                    skill_id=self.skill_id,
                )
            # fall through to ffmpeg parsing

        ffmpeg = resolve_binary(config, "ffmpeg")
        if not ffmpeg:
            return SkillResult.failed(
                error="neither ffprobe nor ffmpeg is available on this host",
                skill_id=self.skill_id,
            )
        parsed = executor.run([ffmpeg, "-hide_banner", "-i", str(target)], timeout=60)
        info = _parse_ffmpeg_stderr_for_info(parsed.stderr or parsed.stdout or "")
        return SkillResult.ok(output=info, skill_id=self.skill_id)


class FrameExtractSkill(Skill):
    skill_id = "ffmpeg.frames"
    name = "Extract frames"
    description = "Extract N frames from a video as JPEG images (proxy/analysis)."
    skill_type = "ffmpeg"
    permissions = ["ffmpeg"]
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        path = payload.get("path")
        count = int(payload.get("count") or 3)
        out_dir = payload.get("out_dir")
        if not path or not out_dir:
            return SkillResult.failed(
                error="payload.path and payload.out_dir are required", skill_id=self.skill_id
            )
        source = Path(path)
        if not source.is_file():
            return SkillResult.failed(error=f"file not found: {source}", skill_id=self.skill_id)
        target_dir = Path(out_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        ffmpeg = resolve_binary(context.config, "ffmpeg")
        if not ffmpeg:
            return SkillResult.failed(error="ffmpeg is not available on this host", skill_id=self.skill_id)

        pattern = str(target_dir / "frame_%03d.jpg")
        result = _executor(context.config).run(
            [ffmpeg, "-y", "-i", str(source), "-frames:v", str(max(1, count)), pattern],
            timeout=120,
        )
        if not result.ok:
            return SkillResult.failed(error=result.stderr[-500:], skill_id=self.skill_id)
        frames = sorted(str(p) for p in target_dir.glob("frame_*.jpg"))
        return SkillResult.ok(output={"frames": frames}, artifacts=frames, skill_id=self.skill_id)


class ThumbnailSkill(Skill):
    skill_id = "ffmpeg.thumbnail"
    name = "Thumbnail generation"
    description = "Extract a single frame at a timestamp as a JPEG thumbnail."
    skill_type = "ffmpeg"
    permissions = ["ffmpeg"]
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        path = payload.get("path")
        out_path = payload.get("out_path")
        timestamp = float(payload.get("at_seconds") or 1.0)
        if not path or not out_path:
            return SkillResult.failed(
                error="payload.path and payload.out_path are required", skill_id=self.skill_id
            )
        source = Path(path)
        if not source.is_file():
            return SkillResult.failed(error=f"file not found: {source}", skill_id=self.skill_id)

        ffmpeg = resolve_binary(context.config, "ffmpeg")
        if not ffmpeg:
            return SkillResult.failed(error="ffmpeg is not available on this host", skill_id=self.skill_id)
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        result = _executor(context.config).run(
            [ffmpeg, "-y", "-ss", str(timestamp), "-i", str(source),
             "-frames:v", "1", "-q:v", "2", str(out)],
            timeout=120,
        )
        if not result.ok:
            return SkillResult.failed(error=result.stderr[-500:], skill_id=self.skill_id)
        return SkillResult.ok(output={"thumbnail": str(out)}, artifacts=[str(out)], skill_id=self.skill_id)


class AudioLoudnormSkill(Skill):
    skill_id = "ffmpeg.loudnorm"
    name = "Loudness normalisation"
    description = "Normalise audio loudness to EBU R128 (-16 LUFS for online video)."
    skill_type = "ffmpeg"
    permissions = ["ffmpeg"]
    version = "1.0.0"

    def execute(self, payload: dict[str, Any], context: SkillContext) -> SkillResult:
        path = payload.get("path")
        out_path = payload.get("out_path")
        if not path or not out_path:
            return SkillResult.failed(
                error="payload.path and payload.out_path are required", skill_id=self.skill_id
            )
        source = Path(path)
        if not source.is_file():
            return SkillResult.failed(error=f"file not found: {source}", skill_id=self.skill_id)

        ffmpeg = resolve_binary(context.config, "ffmpeg")
        if not ffmpeg:
            return SkillResult.failed(error="ffmpeg is not available on this host", skill_id=self.skill_id)
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        result = _executor(context.config).run(
            [ffmpeg, "-y", "-i", str(source), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
             "-c:v", "copy", str(out)],
            timeout=600,
        )
        if not result.ok:
            return SkillResult.failed(error=result.stderr[-500:], skill_id=self.skill_id)
        return SkillResult.ok(output={"path": str(out)}, artifacts=[str(out)], skill_id=self.skill_id)


def _executor(config: AppConfig) -> ToolExecutor:
    return ToolExecutor(config, PermissionPolicy())


def register_ffmpeg_skills(registry: Any) -> None:
    registry.register(FFmpegProbeSkill())
    registry.register(FrameExtractSkill())
    registry.register(ThumbnailSkill())
    registry.register(AudioLoudnormSkill())
