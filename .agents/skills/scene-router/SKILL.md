---
name: scene-router
description: Deterministic keyword→engine routing with availability checks and a documented fallback chain. No random assignment.
trigger: after scene-plan, before any render
---
# scene-router

## Purpose
Assign each scene an engine: HyperFrames (text/charts/motion), Manim (exact math),
Blender (3D mechanisms), or local media (b-roll) — or explain why a fallback is used.

## Preconditions
Scene list with `narration`/`kind`; `dependency_state.json` fresh (run verify first).

## Rules (in order)
1. Manim keywords (equation|formula|matrix|vector|fourier|laplace|integr|tflops…) → manim.
2. Blender keywords (mechanism|piston|gear|turbine|exploded|cutaway|3d model|…) → blender.
3. Text/chart/graphics keywords (chart|graph|diagram|timeline|bar|typography…) → hyperframes.
4. B-roll keywords (footage|b-roll|broll|stock) → media.
5. Default → hyperframes.

Availability from `dependency_state.json` (not from vibes): if the chosen engine is
not available, fall back along the documented chain with an explicit `reason`
(e.g. manim→hyperframes). The response always includes per-engine availability
and per-scene `engine_requested` vs `engine`.

## Exact commands (API)
`POST /api/scenes/route` `{ "scenes": [ ... ] }` → `{ routes, engine_counts }`

## Failure handling
All engines unavailable → every route carries the reason; the session stops at PLAN.

## Overrides
A human may override a route (e.g. callback scene routed to manim by the word
"kernels" but honest content demands a text card). Overrides must be recorded
with a reason in the assembly manifest — never silently.
