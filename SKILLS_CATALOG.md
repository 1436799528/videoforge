# VIDEOFORGE — Skills Catalog (.agents/skills)

_The autonomy loop only invokes skills from this registry. Each skill is a
`SKILL.md` playbook with preconditions, exact commands and failure handling.
Discovered live at `GET /api/agent-skills` (11/11 found)._

| Skill | Engine / tool | Key commands | State |
|---|---|---|---|
| `dependency-bootstrap` | dependency manager | `GET/POST /api/dependencies*` | verified 2026-12-26 |
| `reference-study` | ffmpeg + numpy (+whisper) | `POST /api/projects/{id}/references/analyze` | verified (synthetic reference) |
| `style-extraction` | style_service | `POST /api/projects/{id}/style/generate|approve`, `/styles/presets/*` | verified (engineering-dark approved+preset) |
| `audio-ingest` | faster-whisper + ffmpeg PCM | `POST /api/pipeline/from-audio` | verified (Piper narration → 172 words) |
| `scene-plan` | audio_pipeline | internal `plan_scenes()` (≤11 s, merge <4 s) | verified (6 scenes from narration) |
| `scene-router` | scene_router | `POST /api/scenes/route` | verified (4 hyperframes + 2 manim, 1 documented override) |
| `hyperframes-author` | Node 22.19 + hyperframes 0.10.75 + chrome-headless-shell | `POST /api/hyperframes/render` | verified (4 scenes, ffprobe-verified) |
| `manim-render` | Manim CE 0.22.1 | `manim -qh scene.py SceneName` | verified (Roofline, MemToChip, 1080p60) |
| `blender-mechanism` | Blender 4.5.16 LTS | `blender --background --python …` | verified Workbench; EEVEE blocked (see DEPENDENCY_AUDIT) |
| `ffmpeg-assembly` | ffmpeg/ffprobe | `POST /api/projects/{id}/assemble`, `GET …/qa-report` | verified (GPU_Explainer_final.mp4) |
| `autonomy-driver` | autonomy service | `POST /api/autonomy/sessions`, `GET …/{id}` | verified (reference_study goal; unit-wired, polls in UI) |

## Invariants (enforced, not aspirational)

1. No skill may run a raw shell — everything is an argv list through the
   service layer or `skills/executor.py`.
2. Installs, network fetches, external publishing and spend require an explicit
   approval id; the default answer is *no*.
3. Every render artifact is ffprobe-verified before it is reported.
4. Router overrides are recorded with a reason in the assembly manifest.
5. Licence note: all engines are open source; compositions/scenes authored
   here are original VIDEOFORGE work; reference media is never redistributed.
