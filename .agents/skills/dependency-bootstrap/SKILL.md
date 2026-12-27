---
name: dependency-bootstrap
description: Detect, verify and (with approval) install the VIDEOFORGE toolchain. Never installs silently; >100 MB downloads require the allow_large flag.
trigger: any studio session start, or when a verify reports a missing tool a plan needs
---
# dependency-bootstrap

## Purpose
Bring the local toolchain to a verified state: FFmpeg, FFprobe, Node ≥ 22.19,
npm/npx, HyperFrames (pinned), chrome-headless-shell, faster-whisper, Edge-TTS,
Piper, Manim, Blender, (optional) Ollama.

## Preconditions
- VIDEOFORGE backend running; `VIDEOFORGE_DATA_DIR` set (defaults to the repo `data/`).
- Network only when installing; verification is fully local.

## Exact commands (API)
1. `GET /api/dependencies` — cached state (may be stale).
2. `POST /api/dependencies/verify` `{ "tools": null }` — runs the real verify command for every tool, persists `dependency_state.json`.
3. `POST /api/dependencies/install` `{ "tools": ["<name>"], "approved": true, "allow_large": false }` — installs ONLY after explicit approval. `allow_large: true` is mandatory when the estimated download exceeds 100 MB (e.g. Blender, Python wheels, chrome-headless-shell).
4. `POST /api/dependencies/uninstall` `{ "tools": ["<name>"], "approved": true }`.

## Direct module use (scripts)
`from videoforge.services import dependency_manager as dm; dm.check_tools(config)`
`dm.hyperframes_command(config, "lint", scene_dir, timeout=180)` — sanctioned argv runner (no shell).

## Failure handling
- Missing tool → report `status="missing"` with the exact verify output; the plan must pick a documented fallback or stop the stage.
- Version too old (Node < 22.19) → blocked with the required version; install the pinned portable Node into `tools/`.
- Download failure → surface stderr tail; never mark a tool available without a passing verify.

## Licence / honesty notes
All tools are upstream open source (FFmpeg LGPL/GPL build, Node MIT, HyperFrames MIT,
Manim CE MIT, Blender GPL). Installs go to `tools/` or user site-packages — never system paths without your OS package manager explicitly.
