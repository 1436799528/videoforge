---
name: audio-ingest
description: MODE A entry — import user narration into the project and transcribe it with faster-whisper (16 kHz mono PCM decoded via ffmpeg; VAD on; int8).
trigger: studio session starts from an existing voice recording / voice note
---
# audio-ingest

## Purpose
Project-local copy of the narration + segment-level transcript + word count.

## Preconditions
- Audio file exists locally (wav/mp3/m4a/flac/ogg). File extension whitelist enforced.
- `ffmpeg` verified; faster-whisper importable; `tiny` model cached or downloadable once (network on first use only).

## Exact commands (API)
`POST /api/pipeline/from-audio` `{ "project_id": N, "audio_path": "<abs>", "title": "…", "whisper_model": "tiny" }`
→ copies audio to `audio/narration.wav`, transcribes, writes `subtitles/narration.srt`,
  plans scenes, routes them, returns everything in one payload.

Direct: `audio_pipeline.import_audio(config, pid, path)`;
`audio_pipeline.transcribe(path, model_size="tiny", max_seconds=None)`.

## Failure handling
- Unsupported extension → validation error listing accepted formats.
- PyAV/ffmpeg decode failure → the service decodes PCM itself via ffmpeg and feeds
  numpy to faster-whisper (PyAV ≥ 19 dropped `metadata_errors`; this is the fix).
- Whisper model fetch failure → segment error text is included; the pipeline stops
  before scene planning rather than fabricating timings.

## Notes
Speech must be intelligible; silence is trimmed by VAD. Word count comes from
the coalesced segment text, not from a separate tokeniser.
