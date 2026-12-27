# VIDEOFORGE — Dependency Audit (Autonomous Studio, §3)

_Audited 2026-12-26 against the live sandbox. Verify with `POST /api/dependencies/verify` — this file is a snapshot, the endpoint is the source of truth._

## How verification works

Every entry in `dependency_manager.TOOLS` declares a real `verify` argv list
(timeout 20 s, no shell). `check_tools()` runs them, classifies
`available | outdated | missing | blocked | error`, and persists
`data/dependency_state.json` (with `checked_at`; served stale with a warning
if older than 15 min). Nothing is "installed" without passing its own verify.

## Roster (verified 2026-12-26 20:54 UTC)

| Tool | Status | Verified via | Notes |
|---|---|---|---|
| ffmpeg | ✅ available | `ffmpeg -version` → n9.0.2-17-g2a571b6068 | symlinked /usr/local/bin + imageio-ffmpeg 0.8.2 |
| ffprobe | ✅ available | `ffprobe -version` → n8.0.1-48 | used for all duration/stream QA |
| node | ✅ available | `node --version` → v22.19.0 | portable, `tools/node-v22.19.0-linux-x64/bin` — install dir must lead PATH (HyperFrames re-spawns `node`) |
| npm-npx | ✅ available | `npx --version` / `npm --version` → 10.9.3 | via portable node |
| hyperframes | ✅ available | `npx --yes hyperframes@0.10.75 --version` → 0.10.75 | pinned |
| chrome-headless-shell | ✅ available | cache probe → linux-158.0.6720.2 | `tools/hyperframes-cache` (mode 700, private) |
| faster-whisper | ✅ available | `python -c import faster_whisper` + CLI `--help` → 1.2.1 | tiny/int8 on CPU |
| edge-tts | ✅ available | `edge-tts --version` → 7.4.3 | network only when actually speaking |
| piper | ✅ available | wrapper `/usr/local/bin/piper` → piper 1.3.0 (roundtrip wav verified) | local en_US-lessac-medium voice, 63 MB model |
| manim | ✅ available | `manim --version` → Manim CE v0.22.1 | -qh render verified |
| blender | ✅ available | `blender --version` → 4.5.16 LTS | `VIDEOFORGE_BLENDER_BIN`; Workbench fallback verified |
| ollama | ❌ missing | `http://localhost:11434` connect refused | LLM paths fail closed (see LLM_PROVIDERS) |

Install tiers (approval-gated): **core** ffmpeg/ffprobe/node/npm-npx/hyperframes;
**media** faster-whisper/edge-tts/piper; **ai** manim/blender/ollama; **web** hyperframes/chrome.
Anything > 100 MB needs `allow_large=true` (Blender ≈ 330 MB, chrome-headless-shell ≈ 150 MB, faster-whisper base ≈ 145 MB).

## HyperFrames specifics (hard-won)

- Node must be the portable 22.19 — the repo's system Node is 20.20.2 and fails the ≥ 22.19 check.
- `HYPERFRAMES_CACHE_DIR` and `HYPERFRAMES_EXTRACT_CACHE_DIR` must point at a private dir (700): `tools/hyperframes-cache`.
- Renders write scratch space; `/tmp` here is tmpfs (992 MB) → `RENDER_FAILED: Low disk space`. The service now sets `TMPDIR=data/tmp` (and/or `VIDEOFORGE_TMPDIR`). Verified: scene01 rendered after the fix.
- Offline compositions only: GSAP vendored at `tools/hf-assets/gsap.min.js`; no CDN fonts (system stack).

## Known blockers (tested) with fallbacks (tested)

1. **Blender EEVEE (Next) on CPU-only sandbox** — `BLENDER_EEVEE_NEXT` ran 16 minutes without producing frames; killed. ✅ Fallback verified: `BLENDER_WORKBENCH` + `color_type='MATERIAL'` renders in ~2 s (640×360, die-slab smoke test). GPU boxes can use EEVEE/Cycles.
2. **HyperFrames on tmpfs `/tmp`** — "Low disk space" despite 935 MB free (render wants > 1 GB+). ✅ Fixed via TMPDIR redirect; renders to `data/tmp`.
3. **PyAV ≥ 19 + faster-whisper** — `transcribe(path)` raises `TypeError: open() got an unexpected keyword argument 'metadata_errors'`. ✅ Fixed: ffmpeg → int16 PCM → numpy float32 fed directly to `WhisperModel.transcribe`.
4. **Manim LaTeX** — MathTex requires a full LaTeX toolchain (absent). ✅ All scenes use `Text` only.
5. **Ollama absent** — LLM stages degrade to the deterministic template generator with an explicit log line (`LLM unavailable; using deterministic template generator`); cloud chain remains per-project opt-in (LLM_PROVIDERS.md).
6. **Piper voice quality** — en_US-lessac-medium is intelligible but flat; acceptable for engineering narration; Edge-TTS (network) is the quality upgrade and is opt-in.
7. **Whisper tiny accuracy** — mishears domain words ("roofline"→"Rufline"). ✅ Subtitles still ship; use `base` for final cuts (one download, approval-gated).

## Quality profiles

`VIDEOFORGE_QUALITY_PROFILE` → `preview=draft`, `standard=looks` (CRF 16-ish), `high=delivery`; `-w 1` always. GPU Explainer rendered at `standard`.
