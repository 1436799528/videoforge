"""Editing-stage agents: media acquisition, frame analysis, edit, QA, export."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from videoforge.agents.base import Agent, AgentResult, AgentTask
from videoforge.agents.utils import sha256_file
from videoforge.core.validation import safe_filename
from videoforge.skills.ffmpeg import FFmpegProbeSkill, resolve_binary
from videoforge.skills.ffmpeg import register_ffmpeg_skills  # noqa: F401  (available to callers)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}
SCENE_HUES = ["0x1b2a4a", "0x343a40", "0x2d4a22", "0x4a2d22", "0x223a4a", "0x3a224a", "0x114b5f"]


def _ext_of(path: Path) -> str:
    return path.suffix.lower()


class MediaAcquisitionAgent(Agent):
    name = "media_acquisition"
    display_name = "Media Acquisition Agent"
    description = (
        "Registers owned local media and (optionally) searches Wikimedia Commons for "
        "openly-licensed assets. Never downloads protected content."
    )
    stage = "media"

    def execute(self, task: AgentTask) -> AgentResult:
        project_id = task.project_id
        query = str(task.inputs.get("query") or task.instruction or "").strip()
        media_dir = task.inputs.get("media_dir")
        download_commons = bool(task.inputs.get("download_commons") or False)
        max_results = max(1, min(int(task.inputs.get("max_results") or 5), 20))

        registered: list[dict[str, Any]] = []
        local_found = 0

        # 1) Local library scan (root confined to the data directory).
        if media_dir:
            root = Path(media_dir).expanduser()
            try:
                data_root = Path(self.config.resolved_data_dir()).resolve()
                resolved = root.resolve()
            except OSError as exc:
                return AgentResult.failed(error=f"invalid media_dir: {exc}", agent_name=self.name)
            if data_root not in resolved.parents and resolved != data_root:
                return AgentResult.failed(
                    error="media_dir must live inside the VIDEOFORGE data directory",
                    agent_name=self.name,
                )
            allowed = set(self.config.allowed_media_extensions)
            for path in resolved.rglob("*"):
                if len(registered) >= 200:
                    break
                if not path.is_file() or _ext_of(path) not in allowed:
                    continue
                asset = self._register_asset(project_id, path, source="local", licence="owned")
                if asset:
                    registered.append(asset)
                    local_found += 1

        # 2) Wikimedia Commons search (CC-licensed); metadata returned, media
        #    downloaded only when explicitly requested.
        commons_results: list[dict[str, Any]] = []
        if query:
            commons = self.registry.invoke("commons.search", {"query": query, "max_results": max_results})
            if commons.success:
                commons_results = commons.output.get("results", [])
            else:
                self.logger.info("commons search unavailable", error=commons.error)

        if download_commons and commons_results:
            from videoforge.core.net import safe_get

            media_out = self._project_dir(project_id, "media", "commons")
            for item in commons_results[:max_results]:
                url = item.get("url")
                if not url:
                    continue
                filename = safe_filename(url.rsplit("/", 1)[-1] or "asset")
                try:
                    raw, _headers = safe_get(url, max_bytes=20 * 1024 * 1024,
                                             allowed_hosts=["commons.wikimedia.org", "upload.wikimedia.org"])
                    dest = media_out / filename
                    dest.write_bytes(raw)
                    asset = self._register_asset(
                        project_id, dest,
                        source="commons",
                        licence=str(item.get("licence") or "unknown-cc"),
                        source_url=str(url),
                        title=str(item.get("title") or filename),
                    )
                    if asset:
                        registered.append(asset)
                except Exception as exc:
                    self.logger.warning("commons download skipped", url=str(url), error=str(exc))

        return AgentResult.ok(
            output={
                "local_found": local_found,
                "commons_results": commons_results,
                "assets_registered": len(registered),
                "assets": registered,
            },
            agent_name=self.name,
        )

    def _register_asset(self, project_id: int, path: Path, *, source: str,
                        licence: str, source_url: str = "", title: str = "") -> dict[str, Any] | None:
        if self.session_factory is None:
            return {"path": str(path), "licence": licence}
        with self.session_factory.create() as session:
            from videoforge.db.repositories.media_repo import MediaRepository

            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            row = MediaRepository(session).add_asset(
                project_id=project_id,
                filename=path.name,
                stored_path=str(path),
                source=source,
                source_url=source_url,
                licence=licence,
                mime_type=_guess_mime(path),
                file_size_bytes=size,
                checksum=sha256_file(path),
                metadata={"title": title or path.name},
            )
            session.commit()
            return {"id": row.id, "filename": row.filename, "source": source,
                    "licence": licence, "source_url": source_url}


def _guess_mime(path: Path) -> str:
    ext = _ext_of(path)
    return {
        ".mp4": "video/mp4", ".mkv": "video/x-matroska", ".mov": "video/quicktime",
        ".webm": "video/webm", ".png": "image/png", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
        ".bmp": "image/bmp", ".mp3": "audio/mpeg", ".wav": "audio/wav",
        ".ogg": "audio/ogg", ".flac": "audio/flac", ".m4a": "audio/mp4",
    }.get(ext, "application/octet-stream")


class FrameAnalysisAgent(Agent):
    name = "frame_analysis"
    display_name = "Frame Analysis Agent"
    description = "Extracts frames and classifies brightness/contrast (proxy analysis for edit planning)."
    stage = "media"

    def execute(self, task: AgentTask) -> AgentResult:
        path = task.inputs.get("path")
        asset_id = task.inputs.get("media_asset_id")
        count = max(1, min(int(task.inputs.get("count") or 4), 12))

        if not path and asset_id and self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.media_repo import MediaRepository

                asset = MediaRepository(session).get(int(asset_id))
                path = asset.stored_path if asset else None
        if not path:
            return AgentResult.failed(error="inputs.path or inputs.media_asset_id required",
                                      agent_name=self.name)

        source = Path(str(path))
        if not source.is_file():
            return AgentResult.failed(error=f"file not found: {source}", agent_name=self.name)

        out_dir = self._project_dir(task.project_id, "work", "frames")
        frames_result = self.registry.invoke(
            "ffmpeg.frames", {"path": str(source), "count": count, "out_dir": str(out_dir)}
        )
        if not frames_result.success:
            return AgentResult.failed(error=frames_result.error or "frame extraction failed",
                                      agent_name=self.name)

        ffmpeg = resolve_binary(self.config, "ffmpeg")
        analyses = []
        for frame_path in frames_result.output.get("frames", []):
            stats = self._frame_stats(ffmpeg, Path(frame_path))
            analyses.append({"path": frame_path, **stats})

        return AgentResult.ok(
            output={"frames": analyses, "frame_count": len(analyses),
                    "summary": self._summarise(analyses)},
            artifacts=frames_result.artifacts,
            agent_name=self.name,
        )

    def _frame_stats(self, ffmpeg: str | None, frame: Path) -> dict[str, Any]:
        if ffmpeg is None:
            return {"brightness": None, "contrast": None, "classification": "unanalysed"}
        raw = frame.with_suffix(".raw")
        result = self.registry.executor.run(
            [ffmpeg, "-y", "-i", str(frame), "-vf", "scale=16:16,format=gray",
             "-f", "rawvideo", str(raw)],
            timeout=60,
        )
        if not result.ok or not raw.is_file():
            return {"brightness": None, "contrast": None, "classification": "unanalysed"}
        data = raw.read_bytes()[:256]
        raw.unlink(missing_ok=True)
        if not data:
            return {"brightness": None, "contrast": None, "classification": "unanalysed"}
        mean = sum(data) / len(data)
        variance = sum((b - mean) ** 2 for b in data) / len(data)
        contrast = variance ** 0.5
        if mean < 60:
            classification = "dark"
        elif mean > 190:
            classification = "bright"
        elif contrast < 25:
            classification = "low-detail"
        else:
            classification = "normal"
        return {"brightness": round(mean, 1), "contrast": round(contrast, 1),
                "classification": classification}

    @staticmethod
    def _summarise(analyses: list[dict[str, Any]]) -> dict[str, int]:
        summary: dict[str, int] = {}
        for item in analyses:
            summary[item["classification"]] = summary.get(item["classification"], 0) + 1
        return summary


class VideoEditingAgent(Agent):
    name = "video_editing"
    display_name = "Video Editing Agent"
    description = (
        "Assembles 720p H.264 segments per scene (owned/CC visuals, narration audio or "
        "generated colour cards), concatenates them, and muxes subtitles."
    )
    stage = "edit"

    def execute(self, task: AgentTask) -> AgentResult:
        project_id = task.project_id
        script_id = task.inputs.get("script_id")
        resolution = str(task.inputs.get("resolution") or "720p")
        include_subtitle_track = bool(task.inputs.get("include_subtitle_track", True))
        self.resource_monitor.require_memory(256)

        width, height = (1280, 720) if resolution == "720p" else (854, 480)

        ffmpeg = resolve_binary(self.config, "ffmpeg")
        if not ffmpeg:
            return AgentResult.failed(error="ffmpeg is not available on this host", agent_name=self.name)

        scenes = self._load_scenes(project_id, script_id)
        if not scenes:
            return AgentResult.failed(
                error="no scenes found; run the scene planning stage first",
                agent_name=self.name,
            )
        voiceovers = self._load_voiceovers(project_id)
        assets = self._load_image_assets(project_id)
        srt_path = self._find_srt(project_id)

        work = self._project_dir(project_id, "work", "render")
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)

        segment_paths: list[Path] = []
        asset_cycle = list(assets)
        try:
            for idx, scene in enumerate(scenes):
                duration = float(scene["duration_seconds"] or 4.0) + 0.4
                audio = voiceovers.get(scene.get("id")) if scene.get("id") is not None else None
                visual = asset_cycle[idx % len(asset_cycle)] if asset_cycle else None
                segment = work / f"segment_{idx:03d}.mp4"
                ok = self._render_segment(ffmpeg, segment, duration, visual, audio,
                                          width, height, idx)
                if not ok:
                    return AgentResult.failed(
                        error=f"failed rendering scene {idx + 1}", agent_name=self.name
                    )
                segment_paths.append(segment)

            concat_file = work / "concat.txt"
            concat_file.write_text(
                "\n".join(f"file '{path}'" for path in segment_paths), encoding="utf-8"
            )
            final_dir = self._project_dir(project_id, "exports")
            final_path = final_dir / "render.mp4"
            concat_cmd = [
                ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
                "-c", "copy", str(final_path),
            ]
            result = self.registry.executor.run(concat_cmd, timeout=self.config.default_job_timeout_seconds)
            if not result.ok:
                return AgentResult.failed(error=result.stderr[-800:], agent_name=self.name)

            if include_subtitle_track and srt_path and srt_path.is_file():
                with_subs = final_dir / "render_with_subs.mp4"
                subs_cmd = [
                    ffmpeg, "-y", "-i", str(final_path), "-i", str(srt_path),
                    "-c", "copy", "-c:s", "mov_text",
                    "-metadata:s:s:0", "language=eng", str(with_subs),
                ]
                subs_result = self.registry.executor.run(subs_cmd, timeout=120)
                if subs_result.ok and with_subs.exists():
                    final_path = with_subs
        except Exception as exc:
            self.logger.exception("render failed", project_id=project_id)
            return AgentResult.failed(error=f"{exc.__class__.__name__}: {exc}", agent_name=self.name)

        duration = self._probe_duration(final_path)
        return AgentResult.ok(
            output={
                "output_path": str(final_path),
                "scenes": len(scenes),
                "resolution": resolution,
                "duration_seconds": duration,
                "used_generated_visuals": 0 if asset_cycle else len(scenes),
                "subtitle_track": bool(include_subtitle_track and srt_path and srt_path.is_file()),
            },
            artifacts=[str(final_path)],
            agent_name=self.name,
        )

    # -- helpers -----------------------------------------------------------------
    def _load_scenes(self, project_id: int, script_id: Any) -> list[dict[str, Any]]:
        if self.session_factory is None:
            return []
        with self.session_factory.create() as session:
            from videoforge.db.repositories.script_repo import SceneRepository, ScriptRepository

            repo = SceneRepository(session)
            if script_id:
                scenes = repo.list_by_script(int(script_id))
            else:
                scripts = ScriptRepository(session).list_by_project(project_id)
                scenes = repo.list_by_script(scripts[0].id) if scripts else []
            return [
                {"id": s.id, "index": s.index, "narration": s.narration,
                 "duration_seconds": s.duration_seconds or 4.0}
                for s in scenes
            ]

    def _load_voiceovers(self, project_id: int) -> dict[int | None, str]:
        if self.session_factory is None:
            return {}
        with self.session_factory.create() as session:
            from sqlalchemy import select

            from videoforge.db.models.media import Voiceover

            rows = session.scalars(
                select(Voiceover).where(Voiceover.project_id == project_id).order_by(Voiceover.id)
            )
            return {row.scene_id: row.audio_path for row in rows if row.audio_path}

    def _load_image_assets(self, project_id: int) -> list[str]:
        if self.session_factory is None:
            return []
        with self.session_factory.create() as session:
            from videoforge.db.repositories.media_repo import MediaRepository

            paths = []
            for asset in MediaRepository(session).list_by_project(project_id):
                ext = _ext_of(Path(asset.stored_path or ""))
                if ext in IMAGE_EXTENSIONS and Path(asset.stored_path).is_file():
                    paths.append(asset.stored_path)
            return paths

    def _find_srt(self, project_id: int) -> Path | None:
        path = Path(self.config.resolved_data_dir()) / "projects" / str(project_id) / "subtitles" / "subtitles.srt"
        return path if path.is_file() else None

    def _render_segment(self, ffmpeg: str, out: Path, duration: float,
                        visual: str | None, audio: str | None,
                        width: int, height: int, index: int) -> bool:
        hue = SCENE_HUES[index % len(SCENE_HUES)]
        scale_pad = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p"

        inputs: list[str] = []
        if visual:
            ext = _ext_of(Path(visual))
            if ext in VIDEO_EXTENSIONS:
                inputs = [ffmpeg, "-stream_loop", "-1", "-t", str(duration), "-i", visual]
            else:
                inputs = [ffmpeg, "-loop", "1", "-t", str(duration), "-i", visual]
        else:
            inputs = [ffmpeg, "-f", "lavfi", "-i",
                      f"color=c={hue}:s={width}x{height}:d={duration}:r=30"]

        if audio:
            audio_inputs = ["-i", audio]
        else:
            audio_inputs = ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={duration}"]

        cmd = [
            *inputs, *audio_inputs,
            "-filter_complex",
            f"[0:v]{scale_pad}[v];[1:a]aresample=48000[a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest", "-t", str(duration), str(out),
        ]
        result = self.registry.executor.run(cmd, timeout=180)
        return result.ok and out.is_file()

    def _probe_duration(self, path: Path) -> float:
        probe = FFmpegProbeSkill()
        result = self.registry.invoke("ffmpeg.probe", {"path": str(path)})
        if result.success:
            return float(result.output.get("duration_seconds") or 0.0)
        return 0.0


class QualityAssuranceAgent(Agent):
    name = "quality_assurance"
    display_name = "Quality Assurance Agent"
    description = "Verifies a render: duration, streams, resolution, file size and checksum."
    stage = "qa"

    def execute(self, task: AgentTask) -> AgentResult:
        path = task.inputs.get("path")
        if not path:
            exports_dir = Path(self.config.resolved_data_dir()) / "projects" / str(task.project_id) / "exports"
            candidate = exports_dir / "render_with_subs.mp4"
            if not candidate.is_file():
                candidate = exports_dir / "render.mp4"
            path = str(candidate)
        target = Path(str(path))
        if not target.is_file():
            return AgentResult.failed(error=f"file not found: {target}", agent_name=self.name)

        probe = self.registry.invoke("ffmpeg.probe", {"path": str(target)})
        if not probe.success:
            return AgentResult.failed(error=f"probe failed: {probe.error}", agent_name=self.name)

        duration = float(probe.output.get("duration_seconds") or 0.0)
        width = int(probe.output.get("width") or 0)
        height = int(probe.output.get("height") or 0)
        streams = probe.output.get("streams") or []

        issues: list[str] = []
        if duration <= 0.0:
            issues.append("duration is zero")
        if (width, height) < (640, 360):
            issues.append(f"resolution {width}x{height} below minimum 640x360")
        if "video" not in streams:
            issues.append("no video stream")
        if "audio" not in streams:
            issues.append("no audio stream")
        file_size = target.stat().st_size
        if file_size < 1024:
            issues.append("file suspiciously small (<1 KiB)")

        checksum = sha256_file(target)
        passed = not issues
        return AgentResult.ok(
            output={
                "path": str(target),
                "passed": passed,
                "issues": issues,
                "duration_seconds": duration,
                "resolution": f"{width}x{height}",
                "streams": streams,
                "file_size_bytes": file_size,
                "checksum_sha256": checksum,
            },
            agent_name=self.name,
        )


class ExportAgent(Agent):
    name = "export"
    display_name = "Export Agent"
    description = "Verifies the latest render, records it in the exports table and checksums it."
    stage = "export"

    def execute(self, task: AgentTask) -> AgentResult:
        project_id = task.project_id
        resolution = str(task.inputs.get("resolution") or "720p")
        source = task.inputs.get("path")
        exports_dir = Path(self.config.resolved_data_dir()) / "projects" / str(project_id) / "exports"

        if not source:
            for candidate in (exports_dir / "render_with_subs.mp4", exports_dir / "render.mp4"):
                if candidate.is_file():
                    source = str(candidate)
                    break
        if not source or not Path(str(source)).is_file():
            return AgentResult.failed(
                error="no rendered file found; run the edit stage first",
                agent_name=self.name,
            )
        src = Path(str(source))

        probe = self.registry.invoke("ffmpeg.probe", {"path": str(src)})
        if not probe.success:
            return AgentResult.failed(error=f"probe failed: {probe.error}", agent_name=self.name)
        duration = float(probe.output.get("duration_seconds") or 0.0)
        checksum = sha256_file(src)

        export_id = None
        final_path = src
        if self.session_factory is not None:
            with self.session_factory.create() as session:
                from videoforge.db.repositories.job_repo import ExportRepository

                repo = ExportRepository(session)
                export = repo.create_export(project_id=project_id, format="mp4",
                                            resolution=resolution)
                session.commit()
                export = repo.mark_success(
                    export,
                    file_path=str(final_path),
                    file_size_bytes=final_path.stat().st_size,
                    duration_seconds=duration,
                    checksum=checksum,
                )
                session.commit()
                export_id = export.id

        return AgentResult.ok(
            output={
                "export_id": export_id,
                "path": str(final_path),
                "format": "mp4",
                "resolution": resolution,
                "duration_seconds": duration,
                "file_size_bytes": final_path.stat().st_size,
                "checksum_sha256": checksum,
            },
            artifacts=[str(final_path)],
            agent_name=self.name,
        )
