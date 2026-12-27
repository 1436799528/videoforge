"""Style guide generation + reusable style presets (spec section 5).

Turns a reference analysis into a VIDEOFORGE original style profile. The
output is always VIDEOFORGE's own identity with measured reference signals as
*inputs* — we never claim to reproduce a channel, a font, or a brand. Users
edit and approve the style; approved styles can be saved as presets and
reapplied to future projects. A style is never assumed universally right.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import NotFoundError, ValidationError
from videoforge.core.logging import get_logger
from videoforge.services.project_layout import project_root

logger = get_logger(__name__)

STYLE_FILES = (
    "STYLE_GUIDE.md",
    "style_profile.json",
    "animation_rules.json",
    "audio_profile.json",
    "typography.json",
    "transition_library.json",
)


def _presets_dir(config: AppConfig) -> Path:
    path = config.resolved_data_dir() / "style_presets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _presets_index(config: AppConfig) -> Path:
    return _presets_dir(config) / "index.json"


def _load_index(config: AppConfig) -> list[dict[str, Any]]:
    path = _presets_index(config)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return list(data) if isinstance(data, list) else []
    except ValueError:
        return []


def _save_index(config: AppConfig, entries: list[dict[str, Any]]) -> None:
    _presets_index(config).write_text(json.dumps(entries, indent=2), encoding="utf-8")


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ValidationError("style preset name must contain at least one alphanumeric character")
    return slug[:64]


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _luminance(hex_color: str) -> float:
    r, g, b = (c / 255 for c in _hex_to_rgb(hex_color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _saturation(hex_color: str) -> float:
    r, g, b = (c / 255 for c in _hex_to_rgb(hex_color))
    mx, mn = max(r, g, b), min(r, g, b)
    if mx == 0:
        return 0.0
    return (mx - mn) / mx


def _approved_guard(config: AppConfig, project_id: int) -> dict[str, Any] | None:
    """Return an early-exit payload if the project's style is already approved.

    Approved (or user-edited) styles are never silently regenerated — callers
    must pass ``force=True`` to overwrite them explicitly. Protects the
    approval workflow from autonomous re-runs.
    """
    root = project_root(config.resolved_data_dir(), project_id)
    settings_path = root / "project.config.json"
    profile_path = root / "style" / "style_profile.json"
    if settings_path.is_file():
        try:
            settings = json.loads(settings_path.read_text(encoding="utf-8")).get("settings", {})
        except (ValueError, OSError):
            settings = {}
        if settings.get("style_approved"):
            return {"project_id": project_id, "skipped": "style already approved; pass force=true to regenerate",
                    "style_dir": str(root / "style")}
    if profile_path.is_file():
        try:
            if json.loads(profile_path.read_text(encoding="utf-8")).get("status") == "user-edited":
                return {"project_id": project_id, "skipped": "style marked user-edited; refusing to overwrite without force",
                        "style_dir": str(root / "style")}
        except (ValueError, OSError):
            pass
    return None


def generate_style_from_analysis(config: AppConfig, project_id: int,
                                 analysis: dict[str, Any], *, name: str = "",
                                 force: bool = False) -> dict[str, Any]:
    if not force:
        guard = _approved_guard(config, project_id)
        if guard is not None:
            return guard
    root = project_root(config.resolved_data_dir(), project_id)
    style_dir = root / "style"
    style_dir.mkdir(parents=True, exist_ok=True)

    palette = list(analysis.get("composition", {}).get("palette_hex") or [])
    usable = [c for c in palette if re.match(r"^#[0-9a-f]{6}$", c or "")]
    if usable:
        ground = min(usable, key=_luminance)
        accent = max(usable, key=_saturation)
        ink = "#e8edf5" if _luminance(ground) < 0.35 else "#11151c"
    else:  # no frames/colours read — fall back to VIDEOFORGE identity
        ground, accent, ink = "#0e1116", "#f59e0b", "#e8edf5"

    scenes = analysis.get("scenes", {})
    median_scene = scenes.get("median_scene_seconds")
    if median_scene is None:
        pacing = "medium"
    elif median_scene < 4:
        pacing = "fast"
    elif median_scene > 8:
        pacing = "slow"
    else:
        pacing = "medium"

    camera_class = (analysis.get("camera") or {}).get("class", "unknown")
    fades = (analysis.get("transitions") or {}).get("fade_candidates") or []
    loudness = (analysis.get("audio") or {}).get("loudness_lufs")
    duration = (analysis.get("file") or {}).get("duration_seconds")

    settings_name = name or f"Reference study — {analysis.get('file', {}).get('name', 'project')}"

    profile = {
        "name": settings_name,
        "engine": "VIDEOFORGE Engineering Visual System",
        "canvas": {"width": 1920, "height": 1080, "fps": 30},
        "palette": {
            "ground": ground, "accent": accent, "ink": ink,
            "signal": "#38bdf8", "result": "#a7f3d0",
            "reference_measured": usable,
        },
        "pacing": {"class": pacing, "median_scene_seconds": median_scene,
                   "narration_wpm": "150-170"},
        "camera": {"reference_motion": camera_class,
                   "rule": "slow dolly/orbit only; 3-5 s holds on annotated frames"},
        "sources": {"reference": analysis.get("reference"),
                    "median_scene_seconds": median_scene,
                    "duration_seconds": duration},
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "licence_note": "Original VIDEOFORGE style derived from measured signals; no third-party assets embedded.",
    }

    animation_rules = {
        "principles": [
            "Motion is information: movement reveals assembly order, force paths, electron flow — never decoration.",
            "One idea per frame; each shot answers one question.",
            "Voiceover drives the cut; pauses let the visual breathe.",
        ],
        "camera": {
            "reference_observed": camera_class,
            "preferred": ["slow push-in", "slow orbit", "locked frame on annotated hold"],
            "avoid": ["whip pans", "handheld shake emulation", "spin transitions"],
        },
        "scene_types": {
            "equation": "manim",
            "circuit": "manim",
            "control_systems": "manim",
            "mechanism_exploded": "blender",
            "semiconductor_section": "blender_or_manim",
            "motion_graphics_text_chart": "hyperframes",
            "footage_broll": "licensed_media",
        },
        "transitions": {"default": "hard cut on voice beats",
                        "scene_change": "300 ms xfade",
                        "detected_fades": fades},
        "pacing": {"class": pacing,
                   "target_shot_seconds": (8, 12) if pacing == "slow" else ((2, 5) if pacing == "fast" else (5, 9))},
    }

    audio_profile = {
        "loudness_target_lufs": -16.0,
        "true_peak_dbtp": -1.5,
        "lra_range": 11,
        "ducking_db_under_voice": 12,
        "room_tone_db": -45,
        "reference_measured": {"loudness_lufs": loudness,
                               "true_peak_dbtp": (analysis.get("audio") or {}).get("true_peak_dbtp")},
        "note": "LUFS target is VIDEOFORGE policy, not a copy of the reference.",
    }

    typography = {
        "identity": "VIDEOFORGE Engineering Visual System",
        "heading": {"stack": "Inter, system-ui, sans-serif", "weight": 700,
                    "tracking": "-0.02em", "transform": "uppercase"},
        "body": {"stack": "Inter, system-ui, sans-serif", "weight": 400},
        "values": {"stack": "JetBrains Mono, ui-monospace, monospace", "weight": 500},
        "labels": {"max_words": 6, "leader_line": "1.5px stroke, 45°/90° elbows, dot anchor"},
        "reference_note": "Reference fonts are never identified or copied; VIDEOFORGE identity is used.",
    }

    transitions = {
        "library": [
            {"name": "hard_cut", "use": "on voice beats", "duration_ms": 0},
            {"name": "xfade_fade", "use": "scene changes", "duration_ms": 300},
            {"name": "xfade_slideleft", "use": "process step advances", "duration_ms": 400},
            {"name": "xfade_circleopen", "use": "reveal/magnify moments", "duration_ms": 450},
            {"name": "fade_to_black", "use": "topic endings", "duration_ms": 600},
        ],
        "reference_detected_fades": fades,
    }

    guide = _render_guide(settings_name, analysis, profile, animation_rules,
                          audio_profile, typography, transitions, pacing, camera_class,
                          ground, accent, usable)

    files = {
        "STYLE_GUIDE.md": guide,
        "style_profile.json": json.dumps(profile, indent=2),
        "animation_rules.json": json.dumps(animation_rules, indent=2),
        "audio_profile.json": json.dumps(audio_profile, indent=2),
        "typography.json": json.dumps(typography, indent=2),
        "transition_library.json": json.dumps(transitions, indent=2),
    }
    written: list[str] = []
    for filename, content in files.items():
        (style_dir / filename).write_text(content, encoding="utf-8")
        written.append(str(style_dir / filename))
    logger.info("style profile generated", project_id=project_id, files=len(written))
    return {"project_id": project_id, "style_dir": str(style_dir),
            "files": written, "profile": profile}


def _render_guide(name: str, analysis: dict[str, Any], profile: dict[str, Any],
                  animation_rules: dict[str, Any], audio_profile: dict[str, Any],
                  typography: dict[str, Any], transitions: dict[str, Any],
                  pacing: str, camera_class: str, ground: str, accent: str,
                  usable_palette: list[str]) -> str:
    scenes = analysis.get("scenes", {})
    audio = analysis.get("audio", {})
    measured = ", ".join(usable_palette) or "n/a (no frames read)"
    transcript = (analysis.get("transcript") or {})
    return f"""# {name}

_VIDEOFORGE Engineering Visual System — style profile derived from an
authorised reference analysis. All reference-derived values are labelled
**(measured)** and are heuristic; all rules are VIDEOFORGE's own._

## Visual direction
Ground `{ground}` · accent `{accent}` · ink `{profile['palette']['ink']}` ·
signal `#38bdf8` · result `#a7f3d0`. Near-black blue-slate background with a
faint engineering grid. One idea per frame. **(palette measured: {measured})**

## Palette (measured from reference frames)
{measured}

## Camera
Observed reference motion: **{camera_class}** (heuristic).
Rules: slow dolly and orbit only; 3–5 s holds on annotated frames; cut on
voice beats. Never emulate handheld shake.

## Composition
- Subject anchored on power points (rule of thirds); measured third-energy per frame in analysis JSON.
- Labels: max 6 words, 1.5 px leader lines at 45°/90° elbows with dot anchors.
- Scale bar or dimension callout whenever a physical size is stated.

## Pacing
Class: **{pacing}** (median scene {scenes.get('median_scene_seconds')} s
**(measured)**). Narration 150–170 wpm. Target shot length:
{animation_rules['pacing']['target_shot_seconds']} s.

## Storytelling structure
Hook (0–10 s) → mechanism overview → step-by-step mechanism reveal →
"why it matters" close. Each section = one visual question answered.
Reference structure markers in transcript (first 120 s):
{transcript.get('word_count', 'n/a')} words analysed.

## Animation conventions
Equations/circuits → Manim · mechanisms/exploded views → Blender ·
text/charts/motion graphics → HyperFrames (or FFmpeg overlay fallback).
Motion reveals mechanism, never decorates. See `animation_rules.json`.

## Transitions
Hard cut on voice beats; 300 ms crossfade for scene changes; fades only at
topic boundaries. Reference fade candidates (if any):
{(transitions.get('reference_detected_fades') or [])}

## Audio
Target −16 LUFS integrated, −1.5 dBTP (VIDEOFORGE policy). BGM ducked 12 dB
under voice; room tone −45 dB. Voice is always intelligible over styling.
Reference loudness measured: {audio.get('loudness_lufs')} LUFS
(**(measured)**, not a target).

## Subtitle styling
Monospace for values, sentence case, max 42 chars/line, bottom safe-area,
soft black plate (60% alpha) behind text; burned only when platform requires.

## Typography
VIDEOFORGE identity (Inter/system sans + JetBrains Mono for values).
Reference fonts are never copied or claimed. See `typography.json`.

## What this style is NOT
Not a clone of any channel, not a licence to reuse reference assets, and
never a substitute for factual accuracy. If a mechanism is unknown, it is
omitted or labelled — never invented.
"""


# --- persistence / reuse ---------------------------------------------------------

def approve_style(config: AppConfig, project_id: int, session_factory: Any) -> dict[str, Any]:
    """Mark the project's style as user-approved (merges project settings)."""
    with session_factory.create() as session:
        from videoforge.db.models.project import Project

        project = session.get(Project, project_id)
        if project is None:
            raise NotFoundError(f"project {project_id} not found")
        settings = dict(project.settings or {})
        settings["style_approved"] = True
        settings["style_approved_at"] = datetime.now(timezone.utc).isoformat()
        project.settings = settings
        session.commit()
        # Keep the human-visible manifest in sync — the approval guard reads it.
        manifest_path = project_root(config.resolved_data_dir(), project_id) / "project.config.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
            manifest_settings = dict(manifest.get("settings", {}))
            manifest_settings["style_approved"] = True
            manifest["settings"] = manifest_settings
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass
    return {"project_id": project_id, "style_approved": True}


def style_status(config: AppConfig, project_id: int) -> dict[str, Any]:
    style_dir = project_root(config.resolved_data_dir(), project_id) / "style"
    return {
        "project_id": project_id,
        "style_dir": str(style_dir),
        "files": {name: (style_dir / name).is_file() for name in STYLE_FILES},
        "exists": style_dir.is_dir() and any((style_dir / n).is_file() for n in STYLE_FILES),
    }


def save_preset(config: AppConfig, project_id: int, name: str) -> dict[str, Any]:
    slug = _slugify(name)
    style_dir = project_root(config.resolved_data_dir(), project_id) / "style"
    missing = [n for n in STYLE_FILES if not (style_dir / n).is_file()]
    if missing:
        raise ValidationError(f"project {project_id} style is incomplete; missing: {missing}")
    dest = _presets_dir(config) / slug
    dest.mkdir(parents=True, exist_ok=True)
    for filename in STYLE_FILES:
        shutil.copyfile(style_dir / filename, dest / filename)
    entries = _load_index(config)
    entry = {"name": name, "slug": slug, "source_project": project_id,
             "created_at": datetime.now(timezone.utc).isoformat()}
    entries = [e for e in entries if e.get("slug") != slug] + [entry]
    _save_index(config, entries)
    return {"preset": entry, "path": str(dest)}


def list_presets(config: AppConfig) -> list[dict[str, Any]]:
    return _load_index(config)


def apply_preset(config: AppConfig, project_id: int, preset: str, *,
                 force: bool = False) -> dict[str, Any]:
    entries = _load_index(config)
    entry = next((e for e in entries if e.get("slug") == preset or e.get("name") == preset), None)
    if entry is None:
        raise NotFoundError(f"style preset {preset!r} not found")
    source = _presets_dir(config) / entry["slug"]
    dest = project_root(config.resolved_data_dir(), project_id) / "style"
    dest.mkdir(parents=True, exist_ok=True)
    marker = dest / "STYLE_GUIDE.md"
    if marker.exists() and not force:
        raise ValidationError(
            "target style/ already contains a style guide; pass force=true to overwrite")
    for filename in STYLE_FILES:
        candidate = source / filename
        if candidate.is_file():
            shutil.copyfile(candidate, dest / filename)
    return {"project_id": project_id, "applied": entry["slug"],
            "style_dir": str(dest), "preset": entry}
