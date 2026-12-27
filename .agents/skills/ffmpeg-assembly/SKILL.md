---
name: ffmpeg-assembly
description: Normalise scene clips, concat, mux narration + mov_text subtitles, and produce the QA verdict. Every stage is ffmpeg/ffprobe on real files.
trigger: all scene clips rendered and verified
---
# ffmpeg-assembly

## Purpose
`exports/<output>.mp4` + `logs/assembly_manifest.json` + `logs/qa_report.json`.

## Preconditions
Scene clips exist and ffprobe can read them; narration WAV present; optional SRT.

## Exact commands (API)
`POST /api/projects/{id}/assemble` `{ "output_name": "final.mp4", "clips": null, "whisper_model": "tiny", "overrides": {…} }`
Null clips → deterministic auto-map: equation-kind scenes ← `manim_*` clips (in order), rest ← remaining clips (in order); any count mismatch is a 422, never a guess.
`GET /api/projects/{id}/scene-clips` lists clip paths + durations (ffprobe).
`GET /api/projects/{id}/qa-report` reads the persisted manifest.

## What the stages do
1. `normalize_scene_clip`: fps=30, scale 1920×1080 (decrease+pad), setsar=1, yuv420p, tpad freeze-clone tail, hard `-t` at planned duration.
2. concat demuxer (`-c copy`-safe re-encode at crf 22), narration aac 192k, subtitles muxed as mov_text (`-c:s mov_text`).
3. `qa_report`: ffprobe duration + streams; `has_video`/`has_audio`; ok only if both.
4. Manifest: per-scene source/engine/override-reason, engine summary, wall-clock, sha256.

## Failure handling
Any unreadable clip → stage fails before concat; partial normalized files are in
`scenes/normalized/` and safe to re-run (idempotent). Subtitle mux failure on odd
SRT → re-encode without `-c copy` subtitles or remux only streams that exist.
Never report success without ffprobe reading the final file.
