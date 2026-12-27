---
name: manim-render
description: Render exact mathematical/diagram animation with Manim Community Edition. Text-based only by default (no LaTeX dependency). Verified scenes land in the project's scenes/ dir.
trigger: a scene routed to manim
---
# manim-render

## Purpose
Programmatic, reproducible math/geometry animation: rooflines, flow diagrams, wavefronts.

## Preconditions
`manim` importable (Manim CE ≥ 0.19); `ffmpeg` verified; LaTeX NOT required if scenes use `Text` (never `MathTex`) — pick fonts via config where needed.

## Exact commands
`manim -qh <scene_file>.py <SceneName> --media_dir ./media` → `media/videos/<scene>/1080p60/<SceneName>.mp4`
Quality ladder: `-ql` 480p15 (draft) → `-qh` 1080p60? (manim: 720p30) → `-qk` 4K.
After render: `cp` into project `scenes/` as `manim_<slug>.mp4`; normalize via
`audio_pipeline.normalize_scene_clip` (fps 30, 1920×1080, freeze-pad to the scene's
planned duration).

## Reference implementation
`tools/manim_scenes/gpu_roofline.py` (Roofline) and `tools/manim_scenes/mem_to_chip.py`
(MemToChip) — both render on the VIDEOFORGE target hardware without LaTeX.

## Failure handling
- LaTeX error → you used MathTex; switch to Text.
- Scene longer than planned → clamp with `-t` at assembly; shorter → freeze-pad clone.
- Partial movie files are cache — safe to delete, never shipped.

## Honesty
Axes and labels are generic models (roofline); no fabricated chip specifications.
