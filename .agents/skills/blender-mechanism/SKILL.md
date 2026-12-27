---
name: blender-mechanism
description: Render 3D mechanism/exploded-view shots headlessly. On CPU-only boxes EEVEE can stall — Workbench is the tested fallback.
trigger: a scene routed to blender
---
# blender-mechanism

## Purpose
One establishing still or a short turntable for mechanical content (gear trains, dies, exploded views).

## Preconditions
`blender_bin` configured (`VIDEOFORGE_BLENDER_BIN`) or `blender` on PATH ≥ 4.x LTS;
`--background` headless usage; no GPU assumed.

## Exact commands
Still: `blender --background --python tools/blender-smoke/die_shot_workbench3.py` (Workbench engine, ~2 s).
Animation: `scene.render.engine='BLENDER_WORKBENCH'`, short frame ranges, 640×360;
raise resolution only on GPU boxes.
Output → project `scenes/blender_<slug>.mp4|png`.

## Tested blocker + fallback (documented)
`BLENDER_EEVEE_NEXT` on the VIDEOFORGE CPU-only sandbox spins without completing
(16 min, no frames). Fallback that passes: `BLENDER_WORKBENCH` with
`scene.display.shading.color_type='MATERIAL'` — renders die-slab smoke test in ~2 s.
Cycles is not viable on this hardware.

## Failure handling
GPU/GL context errors → drop to Workbench before declaring a blocker; record both
attempts in the session log. Never fake a frame.
