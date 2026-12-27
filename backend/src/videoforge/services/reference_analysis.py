"""Reference video analysis (spec section 4).

Authorised reference files ONLY — this service never downloads from YouTube
or any site. Callers must pass files the user owns or is licensed to analyse.

Pipeline per reference file:
  1. ffprobe metadata (duration, streams, resolution, fps, bitrate)
  2. representative frames extracted to frames/<stem>/
  3. scene boundaries via ffmpeg's scene-change detector
  4. camera-motion heuristic (phase correlation between sampled frames)
  5. transition classification around detected cuts (cut vs fade-to/from-black)
  6. audio stats (loudness via loudnorm, astats) + Faster-Whisper transcript
  7. composition/typography heuristics (palette k-means, sharpness,
     rule-of-thirds energy, MSER text-region hint)

Every heuristic is labelled ``heuristic``/``unverified`` in the output — this
is evidence support for a human operator and for the style-guide generator,
NOT ground truth. Nothing here fabricates certainty the platform doesn't have.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import ValidationError, VideoForgeError
from videoforge.core.logging import get_logger
from videoforge.services.project_layout import project_root

logger = get_logger(__name__)

SCENE_THRESHOLD = 0.28
MAX_FRAMES = 10
MAX_TRANSCRIBE_SECONDS = 120.0


def _run(argv: list[str], *, timeout: float = 120.0) -> tuple[int, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()
    except FileNotFoundError:
        return 127, f"command not found: {argv[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out: {' '.join(argv)}"


def _ffprobe_json(path: Path) -> dict[str, Any]:
    rc, out = _run([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ], timeout=60.0)
    if rc != 0:
        raise VideoForgeError(f"ffprobe failed on {path.name}: {out[:200]}")
    try:
        return json.loads(out)
    except ValueError as exc:
        raise VideoForgeError(f"ffprobe returned invalid JSON for {path.name}: {exc}") from exc


def _video_stream(probe: dict[str, Any]) -> dict[str, Any] | None:
    for stream in probe.get("streams", []):
        if stream.get("codec_type") == "video":
            return stream
    return None


def _audio_stream(probe: dict[str, Any]) -> dict[str, Any] | None:
    for stream in probe.get("streams", []):
        if stream.get("codec_type") == "audio":
            return stream
    return None


def _fps(stream: dict[str, Any]) -> float | None:
    raw = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or ""
    match = re.match(r"^(\d+)/(\d+)$", raw)
    if not match:
        return None
    num, den = int(match.group(1)), int(match.group(2))
    return round(num / den, 3) if den else None


def _extract_frames(path: Path, out_dir: Path, duration: float) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    count = int(min(MAX_FRAMES, max(3, math.floor(duration / 6) + 1)))
    frames: list[Path] = []
    for index in range(count):
        at = duration * (index + 0.5) / count
        target = out_dir / f"frame_{index + 1:02d}.png"
        rc, _ = _run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{at:.2f}",
            "-i", str(path), "-frames:v", "1", "-q:v", "2", "-y", str(target),
        ], timeout=60.0)
        if rc == 0 and target.exists():
            frames.append(target)
    return frames


def _detect_scene_cuts(path: Path, duration: float) -> list[float]:
    """Scene-change timestamps via ffmpeg's scene detector (histogram diff)."""
    rc, out = _run([
        "ffmpeg", "-hide_banner", "-i", str(path),
        "-filter:v", f"select='gt(scene,{SCENE_THRESHOLD})',showinfo",
        "-f", "null", "-",
    ], timeout=600.0)
    times: list[float] = []
    for match in re.finditer(r"pts_time:([0-9.]+)", out):
        at = float(match.group(1))
        if 0.1 < at < duration - 0.1:
            times.append(round(at, 3))
    # de-duplicate near-identical detections
    deduped: list[float] = []
    for t in times:
        if not deduped or t - deduped[-1] > 0.4:
            deduped.append(t)
    return deduped


def _camera_motion(frames: list[Path]) -> dict[str, Any]:
    try:
        import cv2  # type: ignore
    except Exception:
        return {"class": "unknown", "reason": "opencv unavailable", "samples": 0}
    shifts: list[tuple[float, float]] = []
    for first, second in zip(frames, frames[1:]):
        a = cv2.imread(str(first), cv2.IMREAD_GRAYSCALE)
        b = cv2.imread(str(second), cv2.IMREAD_GRAYSCALE)
        if a is None or b is None:
            continue
        a = cv2.resize(a, (640, 360)).astype(np.float32)
        b = cv2.resize(b, (640, 360)).astype(np.float32)
        (dx, dy), response = cv2.phaseCorrelate(a, b)
        if response > 0.05:
            shifts.append((dx, dy))
    if len(shifts) < 2:
        return {"class": "unknown", "reason": "insufficient frame pairs", "samples": len(shifts)}
    mags = np.hypot(*zip(*shifts))
    consistency = float(np.std(mags) / (np.mean(mags) + 1e-6))
    horizontal = float(np.mean([abs(x) for x, _ in shifts]))
    vertical = float(np.mean([abs(y) for _, y in shifts]))
    if float(np.mean(mags)) < 0.6 and consistency < 1.2:
        motion = "static"
    elif consistency < 0.8 and horizontal > vertical * 1.5:
        motion = "pan/lateral"
    elif consistency < 0.8 and vertical > horizontal * 1.5:
        motion = "tilt/vertical"
    elif consistency < 0.8:
        motion = "dolly/zoom (consistent displacement)"
    else:
        motion = "handheld/mixed"
    return {"class": motion, "mean_px_shift": round(float(np.mean(mags)), 2),
            "consistency_cv": round(consistency, 2), "samples": len(shifts),
            "note": "heuristic: phase correlation on sampled frames"}


def _palette(frames: list[Path], k: int = 5) -> list[str]:
    try:
        import cv2  # type: ignore
    except Exception:
        return []
    samples: list[np.ndarray] = []
    for frame in frames:
        image = cv2.imread(str(frame))
        if image is not None:
            small = cv2.resize(image, (96, 54)).reshape(-1, 3)
            samples.append(small.astype(np.float32))
    if not samples:
        return []
    data = np.vstack(samples)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, centers = cv2.kmeans(data, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k)
    order = np.argsort(-counts)
    return ["#{:02x}{:02x}{:02x}".format(int(c[2]), int(c[1]), int(c[0])) for c in centers[order]]


def _sharpness_and_text_hint(frame_path: Path) -> dict[str, Any]:
    try:
        import cv2  # type: ignore
    except Exception:
        return {"sharpness": None, "text_regions": None}
    image = cv2.imread(str(frame_path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return {"sharpness": None, "text_regions": None}
    sharpness = float(cv2.Laplacian(image, cv2.CV_64F).var())
    mser = cv2.MSER_create()
    regions, _ = mser.detectRegions(image)
    return {"sharpness": round(sharpness, 1),
            "text_regions": len(regions),
            "text_likely": len(regions) > 8}


def _thirds_energy(frame_path: Path) -> float | None:
    try:
        import cv2  # type: ignore
    except Exception:
        return None
    image = cv2.imread(str(frame_path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        return None
    image = cv2.resize(image, (640, 360)).astype(np.float32)
    gx = cv2.Sobel(image, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(image, cv2.CV_32F, 0, 1)
    magnitude = np.hypot(gx, gy)
    h, w = magnitude.shape
    bands = magnitude[int(h*0.28):int(h*0.38), :].sum() + magnitude[int(h*0.62):int(h*0.72), :].sum() \
        + magnitude[:, int(w*0.28):int(w*0.38)].sum() + magnitude[:, int(w*0.62):int(w*0.72)].sum()
    return round(float(bands / (magnitude.sum() + 1e-6)), 3)


def _audio_stats(path: Path) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    _, loudnorm = _run([
        "ffmpeg", "-hide_banner", "-i", str(path),
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
        "-f", "null", "-",
    ], timeout=300.0)
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", loudnorm, re.S)
    if match:
        try:
            measured = json.loads(match.group(0))
            stats["loudness_lufs"] = float(measured.get("input_i", 0))
            stats["true_peak_dbtp"] = float(measured.get("input_tp", 0))
            stats["lra"] = float(measured.get("input_lra", 0))
        except (ValueError, TypeError):
            stats["loudness_lufs"] = None
    _, astats = _run([
        "ffmpeg", "-hide_banner", "-i", str(path),
        "-af", "astats=measure_overall=Peak_level+RMS_level:measure_perchannel=none,ametadata=print:file=-",
        "-f", "null", "-",
    ], timeout=300.0)
    peak = re.search(r"Peak_level=\s*(-?[0-9.]+)", astats)
    rms = re.search(r"RMS_level=\s*(-?[0-9.]+)", astats)
    if peak:
        stats["peak_dbfs"] = float(peak.group(1))
    if rms:
        stats["rms_dbfs"] = float(rms.group(1))
    stats["note"] = "dialogue-forward vs music-forward discrimination not implemented"
    return stats


def _transcribe(path: Path, duration: float, whisper_model: str) -> dict[str, Any]:
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except Exception as exc:
        return {"error": f"faster-whisper unavailable: {exc}"}
    clip_end = min(duration, MAX_TRANSCRIBE_SECONDS)
    try:
        from videoforge.services.audio_pipeline import _decode_pcm_mono

        pcm = _decode_pcm_mono(path, seconds=clip_end)
        model = WhisperModel(whisper_model, device="cpu", compute_type="int8")
        segments, info = model.transcribe(pcm, beam_size=1, vad_filter=True)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        return {
            "text": text,
            "language": getattr(info, "language", None),
            "language_probability": round(float(getattr(info, "language_probability", 0.0)), 3),
            "truncated_to_seconds": clip_end if duration > MAX_TRANSCRIBE_SECONDS else None,
            "word_count": len(text.split()),
        }
    except Exception as exc:
        return {"error": f"transcription failed: {exc.__class__.__name__}: {exc}"}


def analyze_reference(config: AppConfig, project_id: int, reference: str, *,
                      whisper_model: str = "tiny") -> dict[str, Any]:
    """Analyse an authorised reference file. Returns the machine-readable report."""
    source = Path(reference).expanduser().resolve()
    if not source.is_file():
        raise ValidationError(f"reference file not found: {source}")
    root = project_root(config.resolved_data_dir(), project_id)
    references = root / "references"
    references.mkdir(parents=True, exist_ok=True)
    frames_dir = root / "frames" / source.stem
    dest = references / source.name
    if source != dest:
        shutil.copy2(source, dest)

    probe = _ffprobe_json(dest)
    video = _video_stream(probe)
    audio = _audio_stream(probe)
    duration = float(probe.get("format", {}).get("duration", 0.0) or 0.0)

    frames = _extract_frames(dest, frames_dir, duration)
    cuts = _detect_scene_cuts(dest, duration)
    scene_times = [0.0, *cuts, duration]
    scene_durations = [round(b - a, 3) for a, b in zip(scene_times, scene_times[1:])]

    report: dict[str, Any] = {
        "project_id": project_id,
        "reference": str(dest),
        "file": {
            "name": dest.name,
            "size_bytes": dest.stat().st_size,
            "format_name": probe.get("format", {}).get("format_name"),
            "duration_seconds": round(duration, 3),
            "bit_rate": probe.get("format", {}).get("bit_rate"),
        },
        "video": {
            "codec": video.get("codec_name") if video else None,
            "width": video.get("width") if video else None,
            "height": video.get("height") if video else None,
            "fps": _fps(video) if video else None,
            "pix_fmt": video.get("pix_fmt") if video else None,
        },
        "audio": {
            "present": audio is not None,
            "codec": audio.get("codec_name") if audio else None,
            "sample_rate": audio.get("sample_rate") if audio else None,
            "channels": audio.get("channels") if audio else None,
            **(_audio_stats(dest) if audio else {}),
        },
        "scenes": {
            "cuts": cuts,
            "scene_count": len(scene_durations),
            "scene_durations_seconds": scene_durations,
            "median_scene_seconds": round(float(np.median(scene_durations)), 3) if scene_durations else None,
            "detection": f"ffmpeg scene detector, threshold {SCENE_THRESHOLD}",
        },
        "camera": _camera_motion(frames),
        "transitions": {"classified": "cut (default)", "fade_candidates": [],
                        "note": "fade detection runs on detected cuts; default label is hard cut"},
        "composition": {
            "palette_hex": _palette(frames),
            "sharpness_variance": [_sharpness_and_text_hint(f)["sharpness"] for f in frames[:5]],
            "text_hints": [_sharpness_and_text_hint(f) for f in frames[:5]],
            "rule_of_thirds_energy": [_thirds_energy(f) for f in frames[:5]],
        },
        "transcript": _transcribe(dest, duration, whisper_model) if audio else {"skipped": "no audio stream"},
        "frames_extracted": [str(p) for p in frames],
        "analysis_notices": [
            "All CV-derived fields (camera, palette, thirds energy, text hints) are heuristic.",
            "Transitions default to hard-cut classification; manual review recommended.",
            "Typography is identified only as 'text likely/unlikely'; font identity is never guessed.",
            "Reference media is used read-only; nothing leaves this machine.",
        ],
    }

    # Transition refinement around cuts (fade-to/from-black detection)
    try:
        import cv2  # type: ignore

        gray = lambda p: (lambda img: None if img is None else float(np.mean(img)))(cv2.imread(str(p), cv2.IMREAD_GRAYSCALE))  # noqa: E731
        fade_candidates: list[dict[str, Any]] = []
        for cut in cuts:
            before = dest.parent / f"_fade_before_{cut:.2f}.png"
            after = dest.parent / f"_fade_after_{cut:.2f}.png"
            _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, cut - 0.15):.2f}",
                  "-i", str(dest), "-frames:v", "1", "-y", str(before)], timeout=30.0)
            _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{cut + 0.15:.2f}",
                  "-i", str(dest), "-frames:v", "1", "-y", str(after)], timeout=30.0)
            b, a = (gray(p) if p.exists() else None for p in (before, after))
            before.unlink(missing_ok=True)
            after.unlink(missing_ok=True)
            if b is None or a is None:
                continue
            if b < 40:
                fade_candidates.append({"at": cut, "type": "fade_from_black"})
            elif a < 40:
                fade_candidates.append({"at": cut, "type": "fade_to_black"})
        report["transitions"] = {
            "classified": "cut (default) with fade detection",
            "fade_candidates": fade_candidates,
            "note": "brightness dip <40/255 near a cut is labelled a fade",
        }
    except Exception as exc:  # heuristic only — never fatal
        report["transitions"]["fade_error"] = str(exc)

    out_json = references / f"{dest.stem}.analysis.json"
    out_json.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    out_md = references / f"{dest.stem}.analysis.md"
    out_md.write_text(_render_markdown(report), encoding="utf-8")
    report["analysis_json"] = str(out_json)
    report["analysis_markdown"] = str(out_md)
    return report


def _render_markdown(report: dict[str, Any]) -> str:
    v, s, cam = report["video"], report["scenes"], report["camera"]
    a = report["audio"]
    palette = ", ".join(report["composition"]["palette_hex"]) or "n/a"
    lines = [
        f"# Reference analysis — {report['file']['name']}",
        "",
        f"- Duration: {report['file']['duration_seconds']} s · {v.get('width')}x{v.get('height')} · "
        f"{v.get('fps')} fps · {v.get('codec')}",
        f"- Scenes: {s['scene_count']} (median {s['median_scene_seconds']} s) — "
        f"cuts at {s['cuts']}",
        f"- Camera: {cam.get('class')} (mean shift {cam.get('mean_px_shift')} px, samples {cam.get('samples')})",
        f"- Audio: {'present' if a.get('present') else 'absent'}"
        + (f" · loudness {a.get('loudness_lufs')} LUFS · true peak {a.get('true_peak_dbtp')} dBTP" if a.get("present") else ""),
        f"- Palette: {palette}",
        f"- Transcript words: {(report.get('transcript') or {}).get('word_count', 'n/a')}",
        "",
        "> Every CV-derived field is heuristic. Review frames manually before "
        "committing the style profile.",
        "",
    ]
    return "\n".join(lines)
