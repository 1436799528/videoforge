"""HyperFrames engine integration (spec section 7).

Generates a self-contained, offline-renderable HTML composition (no CDN
dependencies — GSAP is vendored locally), runs the *actual* HyperFrames CLI
(`hyperframes lint`, `check`, `render`) via argv, and verifies the output MP4
with ffprobe before reporting success. Nothing is simulated: a render only
counts if ffprobe reads the resulting file.

Node >= 22.19 is required (checked by the dependency manager). If Node or a
Chrome for HyperFrames is missing, this service fails with a clear, actionable
error instead of producing a fake render.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any

from videoforge.core.config import AppConfig
from videoforge.core.exceptions import ValidationError, VideoForgeError
from videoforge.core.logging import get_logger
from videoforge.services import dependency_manager as deps
from videoforge.services.project_layout import project_root

logger = get_logger(__name__)

GSAP_VENDOR_PATH = Path("/home/user/tools/hf-assets/gsap.min.js")
QUALITY_MAP = {"preview": "draft", "standard": "looks", "high": "delivery"}


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:64] or "scene"


def _esc(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def generate_composition(spec: dict[str, Any]) -> str:
    """Build the HTML for one engineering explainer scene (inline SVG chart)."""
    duration = float(spec.get("duration", 6.0))
    title = _esc(spec.get("title", "GPU EXPLAINER"))
    kicker = _esc(spec.get("kicker", "VIDEOFORGE · ENGINEERING"))
    bars = list(spec.get("bars", []))[:5]
    bars_html = []
    labels_html = []
    for i, bar in enumerate(bars):
        label = _esc(bar.get("label", f"METRIC {i + 1}"))
        value = float(bar.get("value", 50))
        width = max(4.0, min(100.0, value))
        color = "#f59e0b" if i % 2 == 0 else "#38bdf8"
        y = 430 + i * 92
        bars_html.append(
            f'<rect class="bar" data-final-width="{width * 13.6:.1f}" x="260" y="{y}" '
            f'height="46" rx="6" fill="{color}" width="0"></rect>'
        )
        labels_html.append(
            f'<text class="barlabel" x="260" y="{y - 12}" font-size="26" fill="#9aa7bd" '
            f'font-family="ui-monospace,monospace">{label}</text>'
            f'<text class="barvalue" x="{260 + width * 13.6 + 18:.1f}" y="{y + 32}" '
            f'font-size="28" fill="#e8edf5" font-family="ui-monospace,monospace" '
            f'opacity="0">{value:g}</text>'
        )
    bars_markup = "\n    ".join(bars_html)
    labels_markup = "\n    ".join(labels_html)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1920, height=1080" />
<script src="./assets/gsap.min.js"></script>
<style>
  :root {{ --ground:#0e1116; --ink:#e8edf5; --accent:#f59e0b; --signal:#38bdf8; }}
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  html,body {{ width:1920px; height:1080px; overflow:hidden; background:var(--ground);
    background-image:
      linear-gradient(rgba(60,72,96,.28) 1px, transparent 1px),
      linear-gradient(90deg, rgba(60,72,96,.28) 1px, transparent 1px);
    background-size:96px 96px; font-family:Inter,system-ui,sans-serif; }}
  #root {{ width:100%; height:100%; position:relative; padding:64px 90px; }}
  #kicker {{ color:var(--signal); font:600 24px ui-monospace,monospace; letter-spacing:.14em; }}
  #title {{ color:var(--ink); font-size:96px; font-weight:800; letter-spacing:-.03em;
    line-height:1.02; margin-top:18px; max-width:1500px; }}
  #title .accent {{ color:var(--accent); }}
  svg#chart {{ position:absolute; left:90px; top:330px; }}
  #footer {{ position:absolute; left:90px; bottom:44px; color:#7d8aa3;
    font:500 22px ui-monospace,monospace; letter-spacing:.06em; }}
  #progress {{ position:absolute; left:0; bottom:0; height:8px; background:var(--accent); width:0; }}
</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0"
     data-duration="{duration:.2f}" data-width="1920" data-height="1080">
  <div id="kicker" class="clip" data-start="0" data-duration="{duration:.2f}">{kicker}</div>
  <h1 id="title" class="clip" data-start="0.15" data-duration="{duration:.2f}">{title}</h1>
  <svg id="chart" class="clip" data-start="0.9" data-duration="{max(1.0, duration - 0.9):.2f}"
       width="1740" height="{430 + len(bars) * 92}" viewBox="0 0 1740 {430 + len(bars) * 92}">
    {labels_markup}
    {bars_markup}
  </svg>
  <div id="footer" class="clip" data-start="0.4" data-duration="{duration:.2f}">SOURCE: PUBLIC SPECIFICATION DATA · VIDEOFORGE</div>
  <div id="progress" class="clip" data-start="0" data-duration="{duration:.2f}"></div>
</div>
<script>
  const tl = gsap.timeline({{ paused: true }});
  tl.fromTo("#kicker", {{ opacity: 0, x: -40 }}, {{ opacity: 1, x: 0, duration: 0.45, ease: "power3.out" }}, 0.0);
  tl.fromTo("#title", {{ opacity: 0, y: 46, filter: "blur(10px)" }},
             {{ opacity: 1, y: 0, filter: "blur(0px)", duration: 0.7, ease: "power4.out" }}, 0.15);
  const bars = document.querySelectorAll(".bar");
  bars.forEach((bar, i) => {{
    const target = parseFloat(bar.getAttribute("data-final-width"));
    tl.fromTo(bar, {{ attr: {{ width: 0 }} }},
               {{ attr: {{ width: target }}, duration: 0.9, ease: "power3.out" }}, 0.95 + i * 0.28);
    const value = bar.nextElementSibling && bar.nextElementSibling.nextElementSibling;
  }});
  document.querySelectorAll(".barvalue").forEach((el, i) => {{
    tl.to(el, {{ opacity: 1, duration: 0.3 }}, 1.15 + i * 0.28);
  }});
  document.querySelectorAll(".barlabel").forEach((el, i) => {{
    tl.fromTo(el, {{ opacity: 0 }}, {{ opacity: 1, duration: 0.3 }}, 0.95 + i * 0.28);
  }});
  tl.to("#progress", {{ width: "1920px", duration: {duration:.2f}, ease: "none" }}, 0);
  window.__timelines["main"] = tl;
  tl.seek(0);
</script>
</body>
</html>
"""


def ffprobe_duration(path: Path) -> float | None:
    import subprocess

    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", str(path)],
            capture_output=True, text=True, timeout=30.0)
        data = json.loads(proc.stdout or "{}")
        return float(data.get("format", {}).get("duration", 0.0) or 0.0) or None
    except Exception:
        return None


def render_scene(config: AppConfig, project_id: int, spec: dict[str, Any], *,
                 render: bool = True) -> dict[str, Any]:
    """Generate + verify a HyperFrames scene for *project_id*.

    Returns paths and the real lint/check/render outcomes. Raises on hard
    failure — callers must treat a missing/invalid MP4 as a failed stage.
    """
    root = project_root(config.resolved_data_dir(), project_id)
    animations = root / "animations"
    animations.mkdir(parents=True, exist_ok=True)
    slug = _slugify(str(spec.get("name", "scene")))
    scene_dir = animations / f"hyperframes_{slug}"
    (scene_dir / "assets").mkdir(parents=True, exist_ok=True)

    if not GSAP_VENDOR_PATH.is_file():
        raise VideoForgeError(
            f"vendored GSAP not found at {GSAP_VENDOR_PATH}; HyperFrames scenes need it offline")
    shutil.copyfile(GSAP_VENDOR_PATH, scene_dir / "assets" / "gsap.min.js")

    if spec.get("kind") == "custom":
        src = Path(str(spec.get("html_path", ""))).expanduser().resolve()
        if not src.is_file():
            raise ValidationError(f"custom composition not found: {src}")
        html = src.read_text(encoding="utf-8")
    else:
        html = generate_composition(spec)
    (scene_dir / "index.html").write_text(html, encoding="utf-8")

    report: dict[str, Any] = {"project_id": project_id, "scene_dir": str(scene_dir),
                              "composition": str(scene_dir / "index.html")}

    quality = QUALITY_MAP.get(config.quality_profile, "looks")

    lint_rc, lint_out = deps.hyperframes_command(config, "lint", str(scene_dir),
                                                  timeout=180.0)
    report["lint"] = {"ok": lint_rc == 0, "output_tail": lint_out[-600:]}

    check_rc, check_out = deps.hyperframes_command(config, "check", str(scene_dir),
                                                    timeout=300.0)
    report["check"] = {"ok": check_rc == 0, "output_tail": check_out[-600:]}

    if not render:
        report["render"] = {"skipped": "render=false"}
        return report

    output_path = root / "scenes" / f"hf_{slug}.mp4"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    render_rc, render_out = deps.hyperframes_command(
        config, "render", str(scene_dir), "-o", str(output_path),
        "-q", quality, "-w", "1",  # sequential, memory-safe on 8 GB targets
        timeout=900.0)
    report["render"] = {"ok": render_rc == 0,
                        "duration_ms": int((time.perf_counter() - started) * 1000),
                        "output_tail": render_out[-800:], "quality": quality,
                        "output": str(output_path)}
    if render_rc != 0 or not output_path.is_file():
        err = VideoForgeError(
            f"hyperframes render failed for scene {slug!r}; see report['render']")
        err.report = report
        raise err
    probed = ffprobe_duration(output_path)
    if probed is None or probed <= 0:
        raise VideoForgeError(f"rendered scene {output_path} is unreadable by ffprobe")
    report["render"]["verified_duration_seconds"] = round(probed, 3)
    logger.info("hyperframes scene rendered", project_id=project_id, slug=slug,
                path=str(output_path), duration_seconds=probed)
    return report
