"""Audio-first video generation (spec section 8 — MODE A).

User-supplied narration → transcription → sentence-boundary scene plan →
per-scene engine render → FFmpeg assembly → subtitles → QA report.

The assembly is deterministic and honest about failure: if any scene fails to
render, the pipeline stops with the failing scene identified; partial outputs
remain on disk for inspection (checkpointed resume = re-run with
``skip_rendered=True``).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import ValidationError, VideoForgeError
from videoforge.core.logging import get_logger
from videoforge.services.hyperframes_service import ffprobe_duration
from videoforge.services.project_layout import ensure_project_layout, project_root
from videoforge.services.scene_router import route_scene

logger = get_logger(__name__)

AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}


def _run(argv: list[str], *, timeout: float = 600.0) -> tuple[int, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, f"timed out: {' '.join(argv)}"
    except FileNotFoundError:
        return 127, f"command not found: {argv[0]}"


def import_audio(config: AppConfig, project_id: int, audio_path: str) -> Path:
    source = Path(audio_path).expanduser().resolve()
    if not source.is_file():
        raise ValidationError(f"audio file not found: {source}")
    if source.suffix.lower() not in AUDIO_EXTENSIONS:
        raise ValidationError(f"unsupported audio extension {source.suffix!r}; "
                              f"allowed: {sorted(AUDIO_EXTENSIONS)}")
    root = project_root(config.resolved_data_dir(), project_id)
    dest_dir = root / "audio"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"narration{source.suffix.lower()}"
    if source.resolve() != dest.resolve():
        shutil.copy2(source, dest)
    return dest


def _decode_pcm_mono(path: Path, *, seconds: float | None = None) -> "object":
    """Decode to 16 kHz mono float32 numpy via ffmpeg.

    PyAV >= 19 removed the ``metadata_errors`` argument that faster-whisper's
    file-decoding path passes, so we feed numpy PCM directly — this also makes
    the decoding explicit and dependency-simple.
    """
    import numpy as np

    argv = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path),
            "-ac", "1", "-ar", "16000", "-f", "s16le"]
    if seconds is not None:
        argv += ["-t", str(seconds)]
    argv.append("-")
    proc = subprocess.run(argv, capture_output=True, timeout=600.0)
    if proc.returncode != 0:
        raise VideoForgeError(f"ffmpeg PCM decode failed for {path.name}: "
                              f"{proc.stderr.decode(errors='ignore')[-200:]}")
    return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe(path: Path, *, model_size: str = "tiny",
               max_seconds: float | None = None) -> dict[str, Any]:
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except Exception as exc:
        raise VideoForgeError(f"faster-whisper unavailable: {exc}") from exc
    device = "cpu"
    model = WhisperModel(model_size, device=device, compute_type="int8")
    pcm = _decode_pcm_mono(path, seconds=max_seconds)
    segments, info = model.transcribe(pcm, beam_size=1, vad_filter=True,
                                      word_timestamps=False)
    segment_list = [{"start": float(s.start), "end": float(s.end), "text": s.text.strip()}
                    for s in segments]
    text = " ".join(s["text"] for s in segment_list).strip()
    return {
        "text": text,
        "language": getattr(info, "language", None),
        "segments": segment_list,
        "word_count": len(text.split()),
        "model": model_size,
    }


def write_srt(segments: list[dict[str, Any]], dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)

    def stamp(t: float) -> str:
        ms = int(round((t - int(t)) * 1000))
        s = int(t) % 60
        m = (int(t) // 60) % 60
        h = int(t) // 3600
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    lines: list[str] = []
    for index, segment in enumerate(segments, start=1):
        text = segment["text"].strip()
        if not text:
            continue
        # hard-wrap long cues at ~80 chars
        chunks = [text[i:i + 84] for i in range(0, len(text), 84)] or [text]
        cue_text = "\n".join(chunks)
        lines += [str(index), f"{stamp(segment['start'])} --> {stamp(segment['end'])}",
                  cue_text, ""]
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest


def plan_scenes(segments: list[dict[str, Any]], total_duration: float, *,
                max_scene_seconds: float = 11.0,
                min_scene_seconds: float = 4.0) -> list[dict[str, Any]]:
    """Group whisper segments into scenes of at most max_scene_seconds."""
    scenes: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for segment in segments:
        text = segment["text"].strip()
        if not text:
            continue
        if current is None:
            current = {"title": text[:72], "narration": text,
                       "start": segment["start"], "end": segment["end"]}
            continue
        proposed_end = segment["end"]
        if proposed_end - current["start"] <= max_scene_seconds:
            current["narration"] = (current["narration"] + " " + text).strip()
            current["title"] = current["title"][:72]
            current["end"] = proposed_end
        else:
            scenes.append(current)
            current = {"title": text[:72], "narration": text,
                       "start": segment["start"], "end": segment["end"]}
    if current is not None:
        scenes.append(current)
    # Merge a too-short trailing scene into its predecessor
    if len(scenes) >= 2 and (scenes[-1]["end"] - scenes[-1]["start"]) < min_scene_seconds:
        scenes[-2]["narration"] += " " + scenes[-1]["narration"]
        scenes[-2]["end"] = scenes[-1]["end"]
        scenes.pop()
    for index, scene in enumerate(scenes):
        scene["id"] = f"scene-{index + 1:02d}"
        scene["duration"] = round(scene["end"] - scene["start"], 3)
        scene["kind"] = _classify_narration(scene["narration"])
    return scenes


def _classify_narration(text: str) -> str:
    lowered = text.lower()
    if re.search(r"\b(equation|formula|calcul|bandwidth|throughput|latency|frames? per second|tp|tflops|"
                 r"compute|memory access|roofline|gigabytes|teraflop)\b", lowered):
        return "equation"
    if re.search(r"\b(chip|die|gpu|core|transistor|pipeline|cache|streaming multiprocessor)\b", lowered):
        return "mechanism"
    if re.search(r"\b(chart|compared|vs|x faster|percent|%|speedup)\b", lowered):
        return "chart"
    return "text"


def normalize_scene_clip(config: AppConfig, src: Path, dest: Path, *, clip_seconds: float) -> Path:
    """Scale/fps/sar-normalize a scene clip and freeze-extend to clip_seconds."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    vf = ("fps=30,scale=1920:1080:force_original_aspect_ratio=decrease,"
          "pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
          f"tpad=stop_mode=clone:stop_duration={max(0.0, clip_seconds):.3f}")
    rc, out = _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(src),
                    "-vf", vf, "-t", f"{clip_seconds:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-an", "-y", str(dest)], timeout=600.0)
    if rc != 0:
        raise VideoForgeError(f"scene normalisation failed for {src.name}: {out[-200:]}")
    return dest


def _ffmpeg_filter_path(path: Path) -> str:
    s = str(path).replace("\\", "/")
    for ch in "':,":
        if ch in s:
            raise VideoForgeError(
                f"cannot burn subtitles: path {s!r} contains {ch!r}, "
                "which breaks ffmpeg filter escaping")
    return s


def _caption_vf(srt: Path | None) -> str | None:
    """Pick a burn-in caption filter for the output video.

    Prefers a sibling ``.ass`` (full styling control, PlayRes sized to the
    canvas) next to the given ``.srt``; falls back to the ``.srt`` itself with
    a compact force_style. Returns None when no captions are to burn.
    """
    if not srt or not srt.is_file():
        return None
    ass = srt.with_suffix(".ass") if srt.suffix.lower() == ".srt" else None
    if ass and ass.is_file():
        logger.info("burning ass captions", ass=str(ass))
        return f"ass='{_ffmpeg_filter_path(ass)}'"
    logger.info("burning srt captions", srt=str(srt))
    return (f"subtitles='{_ffmpeg_filter_path(srt)}':force_style='"
            "FontName=Liberation Sans,FontSize=26,Bold=1,Alignment=2,MarginV=42,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H99000000,BorderStyle=3'")


def assemble(config: AppConfig, parts: list[Path], narration: Path, srt: Path | None,
             dest: Path, *, total_seconds: float) -> Path:
    list_file = dest.parent / ".assembly_concat.txt"
    list_file.write_text("\n".join(f"file '{p.as_posix()}'" for p in parts), encoding="utf-8")
    dest.parent.mkdir(parents=True, exist_ok=True)
    argv = ["ffmpeg", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-i", str(narration)]
    if srt and srt.is_file():
        argv += ["-i", str(srt)]
    argv += ["-map", "0:v:0", "-map", "1:a:0"]
    if srt and srt.is_file():
        argv += ["-map", "2:0", "-c:s", "mov_text"]
    caption_vf = _caption_vf(srt)
    if caption_vf:
        argv += ["-vf", caption_vf]
    argv += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
             "-c:a", "aac", "-b:a", "192k", "-t", f"{total_seconds:.3f}",
             "-movflags", "+faststart", "-y", str(dest)]
    rc, out = _run(argv, timeout=900.0)
    list_file.unlink(missing_ok=True)
    if rc != 0:
        raise VideoForgeError(f"ffmpeg assembly failed: {out[-300:]}")
    return dest


def qa_report(config: AppConfig, dest: Path, *, project_id: int,
              scenes: list[dict[str, Any]],
              transcript: dict[str, Any]) -> dict[str, Any]:
    duration = ffprobe_duration(dest)
    rc, streams = _run(["ffprobe", "-v", "quiet", "-print_format", "json",
                        "-show_streams", str(dest)], timeout=60.0)
    has_video = has_audio = False
    if rc == 0:
        try:
            decoded = json.loads(streams).get("streams", [])
            has_video = any(s.get("codec_type") == "video" for s in decoded)
            has_audio = any(s.get("codec_type") == "audio" for s in decoded)
        except ValueError:
            pass
    report = {
        "output": str(dest),
        "duration_seconds": duration,
        "has_video": has_video, "has_audio": has_audio,
        "scenes_rendered": len(scenes),
        "word_count": transcript.get("word_count"),
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "ok": bool(duration and duration > 0 and has_video and has_audio),
    }
    logs = project_root(config.resolved_data_dir(), project_id) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "qa_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
