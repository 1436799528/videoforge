# VIDEOFORGE AI — Running locally

_Verified 2026-12-26 on Debian 13, Python 3.13.18, Node 20.20.2._

## Prerequisites

- Python ≥ 3.11 and Node ≥ 20
- FFmpeg — `/usr/local/bin/ffmpeg` symlinks the imageio-ffmpeg bundle here;
  on a normal machine install FFmpeg on PATH and skip the symlink
- Optional: [Ollama](https://ollama.com) on `localhost:11434` for real AI script
  generation (without it, the script stage falls back to a deterministic
  template generator, clearly labelled `fallback:template`)

### Creative & audio engines (installed in this sandbox, 2026-12-26)

| Engine | Where | Env override |
|---|---|---|
| Manim Community 0.22.1 | `/usr/local/bin/manim` | `VIDEOFORGE_MANIM_BIN` |
| Blender 4.5.16 LTS | `/home/user/tools/blender-4.5.16-linux-x64/blender` | `VIDEOFORGE_BLENDER_BIN` |
| Piper TTS 1.9.2 + voices | `/usr/local/bin/piper` (wrapper), models in `/home/user/tools/piper-voices/` | `VIDEOFORGE_PIPER_BIN`, `VIDEOFORGE_PIPER_MODEL_DIR` |
| faster-whisper 1.2.1 | pip (CPU int8) | `VIDEOFORGE_WHISPER_MODEL` (= tiny here) |
| MoviePy 2.2.1 | pip | — |
| Groq / Gemini / OpenRouter :free (optional) | cloud, opt-in per project | `VIDEOFORGE_GROQ_API_KEY`, `VIDEOFORGE_GEMINI_API_KEY`, `VIDEOFORGE_OPENROUTER_API_KEY` |

Cloud LLMs are **never** called without the project opting in
(`projects.settings.llm_cloud_opt_in: true`, or pipeline input
`llm_cloud_opt_in: true`). Chain order: `VIDEOFORGE_LLM_CLOUD_CHAIN`
(default `groq,gemini,openrouter`). See `docs/LLM_PROVIDERS.md` for the
privacy/quota contract, or `llm.route` in the Skill Manager.

Piper models: download `en_US-lessac-medium.onnx` + `.json` from the
[Piper voices repo](https://huggingface.co/rhasspy/piper-voices) into a folder,
then start the backend with `VIDEOFORGE_PIPER_MODEL_DIR=<folder>`.

Backend in this sandbox is started with:
`VIDEOFORGE_PIPER_MODEL_DIR=/home/user/tools/piper-voices
VIDEOFORGE_BLENDER_BIN=/home/user/tools/blender-4.5.16-linux-x64/blender`


## Backend

```bash
cd backend
pip install -e .          # or: PYTHONPATH=src for ad-hoc runs

# one-time / on schema change
VIDEOFORGE_DATA_DIR=../data \
VIDEOFORGE_DATABASE_URL=sqlite:////abs/path/data/videoforge.db \
python -m alembic upgrade head

# serve the API (binds 127.0.0.1:8765 for the Vite proxy to reach)
VIDEOFORGE_DATA_DIR=../data \
VIDEOFORGE_DATABASE_URL=sqlite:////abs/path/data/videoforge.db \
python -m uvicorn videoforge.api.main:app --host 127.0.0.1 --port 8765
```

## Background worker (only needed for the “Background worker” toggle)

```bash
PYTHONPATH=src python -m videoforge.services.worker
```

The worker claims `queued` jobs, resumes interrupted ones on boot, and
reclaims stale in-flight tasks. Verified with a real crash: SIGKILL
mid-pipeline → restart → the 8 completed stages were not re-run; only
`edit → qa → export` re-executed. See DEVELOPMENT_STATUS.md §Milestone 9.

## Frontend

```bash
cd frontend
npm install
npm run dev     # http://localhost:5173 — proxies /api → 127.0.0.1:8765
npm run build   # production bundle in dist/
```

## Tests

| Suite | Command | Latest result |
|-------|---------|---------------|
| Backend | `cd backend && pytest -q` | 55 passed in 10.70s |
| Frontend smoke | `cd frontend && npx vitest run` | 12/12 passed |
| Frontend types | `cd frontend && npm run typecheck` | clean (strict) |
| Prod build | `cd frontend && npm run build` | OK — 329 kB JS (98 kB gzip) |

## Demo data in the persistent volume

`../data/videoforge.db` contains two demo projects produced through the API
on 2026-12-26:

1. **Tidal Energy Explainer** — full pipeline success; export SHA-256 matches
   the `exports` row.
2. **Crash Resume Demo** — job force-killed at 72.7% and recovered by the
   worker on restart; export checksum matches after resume.

## Known limitations (see DEVELOPMENT_STATUS.md)

- No Ollama/Piper on this machine — script & voice stages use labelled
  fallbacks; install either to exercise the real engines.
- Commons downloads require the descriptive User-Agent shipped in `core/net.py`
  (Wikimedia 403s `python-httpx/x.y.z`). Fixed and verified 2026-12-26.
- `target_scenes` overshoots by one (N+1).
- FrameAnalysisAgent is not wired into the pipeline yet.
- No YouTube API key — discovery is implemented against the official Data API
  but unverified live.
