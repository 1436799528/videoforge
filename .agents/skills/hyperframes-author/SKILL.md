---
name: hyperframes-author
description: Author offline HyperFrames compositions (HTML + vendored GSAP, no CDN) and run the real lint → check → render pipeline. Output MP4 counts only when ffprobe reads it.
trigger: a scene routed to hyperframes
---
# hyperframes-author

## Purpose
Produce verified 1920×1080 scene MP4s from deterministic HTML.

## Preconditions
Node ≥ 22.19 at `VIDEOFORGE_HYPERFRAMES_NODE_DIR/bin`; chrome-headless-shell in
`VIDEOFORGE_HYPERFRAMES_CACHE_DIR`; vendored GSAP at `tools/hf-assets/gsap.min.js`;
`TMPDIR` redirected off the tiny tmpfs `/tmp` (the service sets `data/tmp` — render
fails with "Low disk space" otherwise).

## Composition contract (hard requirements)
- Root `div[data-composition-id][data-start][data-duration][data-width=1920][data-height=1080]`.
- Timed children carry `.clip` + `data-start`/`data-duration`.
- Media elements: `<audio>/<video>` with `data-media-start`, `data-volume`, `data-fade-in/out`.
- GSAP via **local** `./assets/gsap.min.js` — never a CDN.
- JS must set `window.__timelines["main"] = gsap.timeline({paused:true})` then `tl.seek(0)`.
- One scene = one file: lint recursively through sub-compositions (`data-composition-src`).

## Exact commands (API)
`POST /api/hyperframes/render` `{ "project_id": N, "spec": {"kind":"custom"|"bars", "name":"…", "html_path":"…"}, "render": true }`
→ returns lint/check output tails, render ok, `verified_duration_seconds` (ffprobe), and the output path `scenes/hf_<slug>.mp4`.
CLI equivalent: `npx hyperframes@0.10.75 lint <dir>` / `check <dir>` / `render <dir> -o out.mp4 -q looks -w 1`.

## Failure handling
- Render needs scratch space: `"Low disk space"` at `/tmp` → service already redirects TMPDIR; if it still fails, free space or set `VIDEOFORGE_TMPDIR`.
- Lint warnings on nested timeline elements → legal to render (exit 0); prefer sub-compositions for long-term cleanliness.
- `RENDER_FAILED` with zero bytes → the scene is missing/invalid; check `report.render.output_tail`.

## Licence
Compositions are VIDEOFORGE originals; fonts = system stack; GSAP is vendored under its licence.
