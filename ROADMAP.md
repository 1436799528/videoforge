# VIDEOFORGE AI — Roadmap

_Last updated: 2026-12-26_

| # | Milestone | Status |
|---|-----------|--------|
| 1 | Repository structure and development foundation | ✅ Complete |
| 2 | Backend, database and migrations | ✅ Complete |
| 3 | Skill registry and tool execution framework | ✅ Complete |
| 4 | Agent orchestrator and task management | ✅ Complete |
| 5 | FFmpeg video processing | ✅ Core complete |
| 6 | Whisper and Piper audio integration | ✅ Complete (real Piper + faster-whisper roundtrip) |
| 9b | Multi-provider LLM fallback (opt-in) | ✅ Implemented; live calls need user keys |
| 7 | Frontend and studio dashboard | ✅ Complete; 13/13 smoke tests (incl. /studio) |
| 8 | Blender, Manim + media acquisition | ✅ Manim render-verified; Blender Workbench fallback verified (EEVEE blocked on CPU-only); Commons live |
| 9 | Complete autonomous video workflow | ✅ Complete |
| 11 | Autonomous Studio integration (§1–14 of integration spec) | ✅ Complete 2026-12-26 (GPU Explainer acceptance) |
| 10 | Integration testing, performance, Windows install docs | ⏳ Pending |

## Remaining work, in order

1. **Milestone 10** — Windows 11/WSL2 acceptance pass; setup guide; code-signing;
   i7-8550U resource tuning; FrameAnalysisAgent wiring; `target_scenes` N+1 fix.
2. **Blender on GPU** — re-verify EEVEE/Cycles on a GPU machine; record numbers.
3. **HyperFrames sub-compositions** — eliminate the 3 lint warnings per scene.
4. **MODE B parity** — route topic→script outputs through scene-router + assembly.
5. **Autonomy goals** — extend beyond `reference_study` once approval-gate UX lands.
6. **Windows packaging** — installer, ffmpeg/node bootstrap script, licence ledger audit.
