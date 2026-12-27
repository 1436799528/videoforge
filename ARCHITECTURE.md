# VIDEOFORGE AI — Architecture

_Last updated: 2026-12-26 (Milestones 1–9 core verified; frontend live)_

## High-level shape

```
┌───────────────────────────── Frontend (React + TS + Vite + Tailwind + shadcn/ui)
│  12 studio pages; talks only to the FastAPI backend over HTTP/JSON.
│  React Query for server state, HashRouter, hand-owned shadcn-style
│  primitives; Vite dev proxy forwards /api → 127.0.0.1:8765 (no
│  backend host in browser code).
│
├───────────────────────────── Backend (FastAPI)
│  api/            routers, request/response schemas, error mapping
│  services/       application services (projects, pipeline, jobs, exports)
│  agents/         orchestrator + 13 specialist agents (typed contracts)
│  skills/         dynamic skill registry, permission policy, tool executor,
│                  creative engines (manim.render, blender.render),
│                  cloud LLM fallback (llm.route: Ollama → Groq/Gemini/OpenRouter :free,
│                  strictly per-project opt-in, circuit-broken, JSONL ledger)
│  db/             SQLAlchemy models, repositories, Alembic migrations
│  core/           config, logging, exceptions, security, validation, DI, resource monitor
│
└───────────────────────────── Data
   SQLite (default) via SQLAlchemy URL — Postgres-ready by config change.
   Media/binaries resolved via config + imageio-ffmpeg fallback.
```

## Design principles

- **Local-first**: no mandatory paid APIs. Ollama on localhost for inference;
  FFmpeg for all media work; Piper for narration; Faster-Whisper for
  transcription. External services are opt-in connectors behind allowlists.
- **Secure by construction**: the AI never receives a shell. All subprocess
  calls are argument lists through `ToolExecutor`, allow-listed executables
  only, wall-clock timeouts, minimal environment, captured+truncated output.
- **Checkpointed & resumable**: jobs/tasks persist to the database; an
  interrupted workflow can be resumed from its checkpoint (section J).
- **Memory-aware**: `ResourceMonitor` samples memory and enforces
  conservative concurrency and model selection for low-RAM machines.
- **Copyright-safe**: asset records carry source URL + licence; YouTube
  discovery uses the official Data API (user's key) and never downloads media;
  scripts are generated originally.

## Request / task flow

1. UI → `POST /api/projects` (project created).
2. UI triggers a workflow (e.g. `POST /api/pipeline/{project_id}/run`) or an
   individual agent.
3. The orchestrator plans tasks (dependency graph), persists them as
   `production_tasks` rows, and dispatches them to agents.
4. Agents call skills through the registry; every invocation is policy-checked
   and audited to `data/audit/skills.jsonl`.
5. Long-running steps (render, voice) write checkpoints; on failure the task
   is retried per policy or stays `failed` for explicit resume.
6. Exports are verified with (f)fmpeg/ffprobe before being marked successful.

## Security boundaries

- `core/security.py`: `secure_path` (no traversal), `build_command` (no shell),
  `mask_secret`/`redact` (never log secrets), extension allowlist.
- `skills/permissions.py`: executable allow-list; shells/BAT/sudo always denied.
- `skills/executor.py`: the only subprocess path; minimal env; timeouts.
- `skills/external_api.py`: outbound HTTP only to configured allowlisted hosts.
- Frontend receives **no** credentials; secrets live only in backend env.

## Database

15 entities: Project, Agent, Skill, ResearchSource, Trend, Script, Scene,
MediaAsset, Transcript, Voiceover, EditingJob, ProductionTask, Export, Log,
Setting. See `backend/src/videoforge/db/models/`. Repositories isolate all
query construction; services/agents never write raw SQL.

## Technology choices

- **SQLite now, Postgres later**: one `database_url` change; repositories and
  migrations are dialect-portable. Enums and JSON columns are used in
  portable ways.
- **Why no httpx-oauth/anthropic etc.**: keep dependencies minimal; Ollama is
  the AI substrate; everything else is stdio/local.

---

## Autonomous Studio extension (2026-12-26, sections 1–13)

The studio gained an Antigravity-style layer **inside** the existing app — no
parallel generator. Everything below is wired into the same FastAPI backend,
the same SQLite database and the same React frontend (new `/studio` route in
the "Autonomous Studio" nav entry).

```
Frontend (React)                     Backend services (all real, all verified)
────────────────────────────────────  ───────────────────────────────────────────
/studio page (§11)                   services/autonomy.py          §1 bounded loop
 ├ dependency manager      §3  ──▶   services/project_layout.py    §2 folder layout
 ├ reference study         §4  ──▶   services/dependency_manager.py§3 verify/install
 ├ style studio            §5  ──▶   services/reference_analysis.py§4 measured signals
 ├ audio-first pipeline    §8  ──▶   services/style_service.py     §5 guide + presets
 ├ scene router            §9  ──▶   services/audio_pipeline.py    §8 MODE A ingest/SRT
 ├ HyperFrames console     §7  ──▶   services/hyperframes_service.py§7 lint/check/render
 ├ assembly & QA                   ──▶ services/scene_router.py     §9 engine routing
 └ autonomy session                ──▶ services/assembly.py        §8/13 normalize+concat+QA
                                            + .agents/skills/*/SKILL.md (§6 registry)
```

### Autonomy loop (§1)
`autonomy.py` implements a bounded OBSERVE → PLAN → EXECUTE → VERIFY → REMEMBER
machine for the `reference_study` goal only. Every EXECUTE step calls a
structured tool; there is no free-form shell anywhere in the loop. Sessions
persist to `data/autonomy/<id>.json` (full stage ledger) and decisions land in
the project `MEMORY.md`. Approval classes (install / network / destructive /
external_publish / spend) are explicit; an unsupported capability fails the
session with the gate named.

### Project layout (§2)
Created on project creation (idempotent) via `ensure_project_layout`: `references/ videos/ audio/ images/ frames/ scenes/ animations/ style/ scripts/ assets/ subtitles/ exports/ logs/` + `project.config.json` + `assets/licence_ledger.jsonl`.

### Dependency manager (§3)
`dependency_manager.py` holds the TOOLS catalogue (12 entries; profiles core /
media / ai / web). `check_tools()` runs the real verify command for each tool
(argv list, timeouts, no shell) and persists `data/dependency_state.json`.
`install_tools()` requires `approved=true`; downloads estimated above 100 MB
require `allow_large=true`. `hyperframes_command()` is the sanctioned HyperFrames
argv runner (prepends the portable Node `bin/` dir, sets
`HYPERFRAMES_CACHE_DIR` + redirects `TMPDIR` to `data/tmp` — renders fail with
"Low disk space" on small tmpfs otherwise).

### Reference analysis (§4)
`reference_analysis.py` — user-owned/authorised files only. Measured: scene cuts
(ffmpeg scene score), median shot length, camera class, palette swatches
(numpy), ebur128 loudness, transcript (faster-whisper, decoded via ffmpeg →
numpy PCM to dodge the PyAV≥19 `metadata_errors` regression). Writes
`frames/`, `<stem>.analysis.{json,md}`. Heuristic values are always labelled
**(measured)** and never licensed for reuse.

### Style system (§5)
`style_service.py` renders `STYLE_GUIDE.md` + five JSON profiles from an
analysis (`style/`), supports user edit then explicit `approve`, and stores
reusable presets under `data/style_presets/` (`engineering-dark` saved from the
GPU Explainer session). There is no global default style.

### HyperFrames (§7)
`hyperframes_service.py` builds self-contained offline compositions (inline SVG,
vendored GSAP 3.15.0 — no CDN) and runs the actual CLI:
`npx hyperframes lint|check|render -q {draft|looks|delivery} -w 1`. The render
only counts when ffprobe reads the resulting MP4 (`verified_duration_seconds`).
QUALITY_MAP: preview→draft, standard→looks, high→delivery. Lint reports
warnings (nested timeline elements) but exits 0; render continues.

### Audio-first (§8)
MODE A only (user audio): `import_audio` (extension whitelist) → `transcribe`
(faster-whisper tiny/int8, VAD) → `write_srt` → `plan_scenes` (≤ 11 s, merge
trailing < 4 s) → scene `_classify_narration` → route → render → assemble.
`assemble_project_video` normalises every clip (fps 30, 1920×1080 pad,
freeze-clone tail), concats, muxes narration + mov_text SRT, runs `qa_report`
(ffprobe streams) and writes `logs/assembly_manifest.json` (sha256, per-scene
engine, override reasons). MODE B (topic→script) remains the existing pipeline.

### Scene router (§9)
`scene_router.py` — deterministic keyword rules (manim=math, blender=mechanism,
hyperframes=text/charts, media=b-roll) + availability from
`dependency_state.json` (never from vibes) with a documented fallback chain and
per-scene `engine_requested` vs `engine` + reason. Human overrides are recorded
in the manifest (see GPU Explainer scene-06).

### Hardware-aware execution (§12)
Target: i7-8550U / 8 GB / Windows 11. Rules enforced across this layer:
- HyperFrames renders with `-w 1` (single worker, ~1–2 GB browser spike) —
  never parallel with Blender+LLM+multi-FFmpeg.
- Manim at `-qh`, Blender at ≤ 360p in Workbench on CPU-only boxes.
- faster-whisper `tiny` + int8 on CPU; PCM decode via ffmpeg (no PyAV).
- `ResourceMonitor` memory-aware degradation (existing, unchanged).
- Quality profiles: `VIDEOFORGE_QUALITY_PROFILE=preview|standard|high` →
  draft/looks/delivery.
- Heavy stages run sequentially; failed stages leave checkpoints (§10).

### Checkpoints (§10)
Per-stage recovery lives in the existing job/task system (`production_tasks`,
checkpoints on jobs) plus the new manifest/analytics: the studio assembly
re-derives the audio plan deterministically and refuses clip/scene count
mismatches with a 422 instead of corrupting output.

### Skill registry (§6)
`.agents/skills/<name>/SKILL.md` — 11 skills (dependency-bootstrap,
reference-study, style-extraction, audio-ingest, scene-plan, scene-router,
hyperframes-author, manim-render, blender-mechanism, ffmpeg-assembly,
autonomy-driver). Discovered live via `GET /api/agent-skills`; catalogued in
`SKILLS_CATALOG.md`.

## GPU Explainer (acceptance vehicle, §13)

`GPU_Explainer_final.mp4` — 58.9 s, 1920×1080, h264/aac + mov_text SRT, sha256
recorded, QA ok, produced through the API + services above: Piper narration →
faster-whisper → 6 scenes → HyperFrames (×4) + Manim (×2: `Roofline`,
`MemToChip`) → assembly. One router override (scene-06, documented in the
manifest). Blender engine path proven via Workbench fallback (EEVEE blocked on
CPU-only box — see DEVELOPMENT_STATUS). Reference → style preset
`engineering-dark` approved and saved. Project re-opens with all artefacts
persisted (`logs/assembly_manifest.json`).
