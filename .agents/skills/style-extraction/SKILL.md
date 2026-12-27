---
name: style-extraction
description: Turn a reference analysis into STYLE_GUIDE.md + 5 JSON profiles; user edits and approves; approved styles become reusable presets.
trigger: after reference-study, before any scene generation
---
# style-extraction

## Purpose
`style/STYLE_GUIDE.md`, `style_profile.json`, `animation_rules.json`,
`audio_profile.json`, `typography.json`, `transition_library.json`.

## Preconditions
`POST /api/projects/{id}/references/analyze` has run; the analysis JSON exists.

## Exact commands (API)
1. `POST /api/projects/{id}/style/generate` `{ "reference_analysis": null }` (null = newest in project).
2. User edits the markdown/JSON (VIDEOFORGE reaction: open the project `style/` dir).
3. `POST /api/projects/{id}/style/approve` `{}` — merges `style_approved` into project settings; recorded.
4. `POST /api/styles/presets/save` `{ "project_id": N, "name": "<slug>" }` — reusable.
5. `POST /api/projects/{id}/style/apply` `{ "preset": "<slug>", "force": false }`.

## What it derives
Median shot length → pacing class + target shot lengths; palette swatches →
ground/accent/signal/result with ink on dark; loudness → noted as measured
context (target stays −16 LUFS policy); camera class → motion rules.
Reference-derived values stay labelled **(measured)**.

## Failure handling
Missing analysis → 422 naming the expected file. Approval without files →
style_status lists which of the 6 artefacts are missing; generate first.

## Honesty notes
Never present measured hues as universal. There is no global default style —
every project gets its own approval. Presets are explicit user saves only.
