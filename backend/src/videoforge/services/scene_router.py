"""Visual scene router (spec section 9).

Deterministic, explainable engine selection per scene. Keyword heuristics +
installed-tool availability + hardware caps. Every decision carries a human
readable ``reason``; when the preferred engine is unavailable the router
reports the fallback chain instead of failing silently. Nothing is routed to
generative images for factual mechanisms (see docs/ENGINEERING_VISUAL_STYLE_GUIDE.md).
"""

from __future__ import annotations

import json
import re
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.services import dependency_manager as deps

_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\b(equation|formula|integr|transfer function|laplace|fourier|matrix|vector|"
                r"circuit|resistor|capacitor|inductor|op-?amp|rlc|bode|phasor|convolution)\b", re.I),
     "manim", "mathematical/circuit content — programmatic animation (Manim) is authoritative and exact"),
    (re.compile(r"\b(exploded|assembly|bearing|gear|gearbox|valve|pump|compressor|turbine|"
                r"semiconductor|lithograph|wafer|fab process|conveyor|engine|crankshaft|cutaway)\b", re.I),
     "blender", "mechanism/industrial process — 3D cutaway/exploded view (Blender headless)"),
    (re.compile(r"\b(chart|bar|graph|stat|metric|kpi|counter|timeline|checklist|flowchart|"
                r"diagram|title|lower third|typography|text|caption|map)\b", re.I),
     "hyperframes", "motion graphics/text/charts — deterministic HTML render (HyperFrames)"),
    (re.compile(r"\b(b-?roll|footage|facility|aerial|crowd|exterior|landscape|stock)\b", re.I),
     "media", "real-world footage — licensed media acquisition, never generative"),
]

_ENGINE_CHECKS = {"manim": "manim", "blender": "blender", "hyperframes": "hyperframes",
                  "media": "ffmpeg"}
_FALLBACKS = ["manim", "hyperframes", "blender"]


def load_availability(config: AppConfig) -> dict[str, str]:
    state = deps.load_state(config).get("tools", {})
    return {name: info.get("status", "missing") for name, info in state.items()}


def route_scene(scene: dict[str, Any], availability: dict[str, str] | None = None) -> dict[str, Any]:
    text = " ".join(str(scene.get(k, "")) for k in ("title", "description", "kind", "narration"))
    chosen: str | None = None
    reason = None
    for pattern, engine, why in _RULES:
        if pattern.search(text):
            chosen, reason = engine, why
            break
    if chosen is None:
        chosen, reason = "hyperframes", "default: motion-graphics/text layout (no specific mechanism detected)"

    if availability is None:
        availability = {}
    requested = chosen
    status = availability.get(_ENGINE_CHECKS.get(chosen, chosen), "unknown")
    if status not in ("available", "unknown"):  # unknown = not checked yet; don't block
        for fallback in _FALLBACKS:
            if fallback != chosen and availability.get(_ENGINE_CHECKS[fallback]) == "available":
                chosen = fallback
                reason = (f"{requested} unavailable (status={status}); "
                          f"falling back to {fallback} — documented limitation, not silent substitution")
                break
        else:
            reason = (f"{requested} unavailable (status={status}) and no fallback installed — "
                      f"stage will fail loudly; install via /api/dependencies")
    return {
        "scene": scene.get("title") or scene.get("id") or "scene",
        "engine_requested": requested,
        "engine": chosen,
        "reason": reason,
        "availability": {e: availability.get(_ENGINE_CHECKS[e], "unknown")
                         for e in ("manim", "blender", "hyperframes")},
    }


def route_scenes(config: AppConfig, scenes: list[dict[str, Any]]) -> dict[str, Any]:
    availability = load_availability(config)
    routes = [route_scene(scene, availability) for scene in scenes]
    return {"routes": routes,
            "engine_counts": {e: sum(1 for r in routes if r["engine"] == e)
                              for e in sorted({r["engine"] for r in routes})}}
