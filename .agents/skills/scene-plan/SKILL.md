---
name: scene-plan
description: Group whisper segments into shots of ≤ 11 s (merge trailing < 4 s), carrying titles, narration, start/end and a keyword-derived content kind.
trigger: after audio-ingest
---
# scene-plan

## Purpose
`plan_scenes()` — deterministic grouping; no LLM required.

## Preconditions
Transcript with `{start, end, text}` segments (from audio-ingest).

## Algorithm (in order)
1. Start a scene at the first segment; accumulate while `end - start ≤ 11.0 s`.
2. Close the scene when adding the next segment would exceed the cap.
3. Merge a trailing scene shorter than 4 s into the previous one.
4. `kind` ← `_classify_narration`: equation keywords (equation|bandwidth|throughput|latency|tflops|…) → `equation`; mechanism keywords (mechanism|piston|turbine|exploded|how it works|…) → `mechanism`; else `text`.
5. Title = first 72 chars of scene text.

## Failure handling
Empty transcript → zero scenes with a clear note; the caller must stop, not invent shots.

## Output contract
Each scene: `{id: scene-NN, title, narration, start, end, duration, kind}`.
The same object flows into scene-router and the assembly manifest.
