---
name: reference-study
description: Analyse a user-owned or authorised reference video into measured signals (frames, palette, pacing, camera, loudness, transcript). No scraping, no protected content.
trigger: user points the studio at a reference they own or are licensed to use
---
# reference-study

## Purpose
Produce `<stem>.analysis.json` (machine) and `<stem>.analysis.md` (human) in the
project `references/` dir, plus `frames/<stem>/` keyframes.

## Preconditions
- The reference file exists locally. VIDEOFORGE refuses URL inputs — download first with your own legal right to the file.
- `ffmpeg`, `ffprobe` verified; faster-whisper optional (transcript skipped with reason if absent).

## Exact commands (API)
`POST /api/projects/{id}/references/analyze` `{ "reference": "<abs path>", "whisper_model": "tiny" }`

## What is measured
Per-frame scene cuts (ffmpeg scene score), median shot length, camera-motion
class (static/dolly/pan/shake heuristic), palette hex swatches (numpy k-means-lite),
integrated loudness/true peak (ebur128), optional transcript word count. Every
measured value is labelled **(measured)** and is heuristic — it is input to a
style decision, never a licence to copy the reference.

## Failure handling
- Unreadable file → 422 with ffprobe stderr tail.
- Whisper model unavailable → analysis continues; `transcript.error` carries the reason.
- Never guess camera class; fall back to `static` + note.

## Licence / honesty notes
Only analyse media the user owns or is authorised to use. The derived style is
VIDEOFORGE's own; no reference frame, logo or asset is embedded in outputs.
