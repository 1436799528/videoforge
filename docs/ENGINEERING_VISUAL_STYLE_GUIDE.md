# VIDEOFORGE AI — Engineering Visual Style System (original)

_Last updated: 2026-12-26_

This is VIDEOFORGE's own visual identity for educational engineering media.
It exists so the pipeline can produce *original, consistent, evidence-safe*
engineering explainers — not so it can imitate any channel.

**Research basis & ethics.** Branch Education (and Jared Owen, Animagraffs,
Lesics) publicly demonstrate that accuracy, torn-down physical references and
voiceover-timed animation outperform generic stock-footage explainers. We
studied those *publicly documented techniques* (their own site describes the
process: research → layout sketches → 3D reconstruction → voiceover-timed
exploded-view animation → peer review → sound design). We copied **no**
assets, models, scripts, voices, brand names, or shot sequences. Every preset
below is VIDEOFORGE's own definition. On-screen, VIDEOFORGE always shows its
own identity, never theirs.

## Non-negotiable principles

1. **Accuracy before beauty.** CAD-accurate geometry, real dimensions,
   labelled parts. If we don't know it, we don't fabricate it — we say so or
   omit it. No invented internal structures presented as fact.
2. **One idea per frame.** Each shot answers one question.
3. **Motion is information.** Movement reveals assembly order, force paths,
   electron flow — it never decorates.
4. **Voiceover drives the cut.** Shots are timed to narration beats, not to
   arbitrary cuts; pauses let the visual breathe.
5. **Licences travel with the asset.** Every external asset records
   source/licence/attribution; attribution ships with every export.
6. **Synthetic media is disclosed.** AI-generated frames/voices are logged;
   exports can carry a disclosure slate.

## Global grammar (applies to all presets)

| Element | VIDEOFORGE convention |
|---|---|
| Master canvas | 1920×1080 @ 30 fps (9:16 and 1:1 derived by reframe, not re-cut) |
| Background | Near-black blue-slate `#0e1116` with a faint 8 px engineering grid (#1c2432, 5 % alpha) |
| Primary accent | Signal amber `#f59e0b` (components), `#38bdf8` (energy/signal flow), `#a7f3d0` (results/values) |
| Warning/heat | `#ef4444` → `#f97316` gradient only for thermal/failure states |
| Text | Bold sans (headings, all-caps for titles); monospace for values/equations |
| Leader lines | 1.5 px stroke, 45°/90° elbows, dot at anchor, ≤ 6 words per label |
| Camera | Slow dolly and orbit only; 3–5 s holds on annotated frames |
| Transitions | Hard cut on voice beats; 300 ms xfade for scene changes; no spins/whooshes |
| Audio | VO −16 LUFS integrated, −1.5 dBTP; BGM ducked −12 dB under VO; room tone −45 dB |
| Pacing | 150–170 wpm narration; 6–9 s median shot length in engineering explainers |
| Identity slate | 1.5 s title card: series mark + episode + topic |

## The nine presets

### 1. Engineering Explainer (default)
Colour-coded block diagrams + section cutaways. Camera: slow push-ins.
Palette: amber/cyan on slate. Use for mechanisms, processes, systems.

### 2. Semiconductor Documentary
Layer-stack cross-sections, electron-flow overlays, mask-step flow. Camera:
macro dolly through die layers. Cyan/teal on deep blue; dopant atoms as
coloured spheres; cutaway reveals per fab step. Use for chips, lithography,
packaging.

### 3. Electrical Engineering Visualisation
Schematics that light up: current paths animate from source to sink; values
appear as monospace callouts. Use AC/DC-specific flow conventions (arrows =
conventional current, drifting dots = charge carriers). Circuit → phasor →
waveform triple-view for AC topics.

### 4. Mechanical Engineering Animation
Exploded views along real assembly axes; cutaway of bearings/gears; torque
and force vectors as arrows. Camera orbits the assembly, then isolates the
sub-system in question.

### 5. Robotics Explainer
Kinematic chains with joint axes highlighted; sensor cones (LiDAR/camera)
drawn as translucent volumes; control loop diagrams synchronised with motion.

### 6. Computer Hardware Documentary
Component fly-throughs (socket, VRM, memory channels, PCIe lanes); die shots
labelled at block level only when sourced from public die documentation or
teardown photos with licence. Never speculate internal micro-architecture
beyond public data.

### 7. Scientific Cross-section Animation
Layered reveals (core–mantle–crust; cell organelles; battery layers); one
layer per beat of narration; scale bar always visible.

### 8. Industrial Manufacturing Documentary
Process flow with throughput callouts; step machines in section; gauge/meter
inserts; sound design = machine hum + impacts; mix VO dominant.

### 9. Cinematic Technical Illustration
For openers/enders: dramatic lighting on a hero model (black backdrop, single
key + rim), slow reveal, minimal text. Use for titles and sponsor-free CTAs.

## How the pipeline chooses the visual method (per scene)

| Scene type | Method (preference order) |
|---|---|
| Equations, signal flow, circuits, control systems | **Manim** programmatic animation |
| Mechanisms, assemblies, cutaways, fab processes | **Blender** generated 3D (class-room scale) or curated Commons stills |
| B-roll of real facilities/phenomena | Licensed stock (Pexels/Pixabay/Internet Archive/Commons, keys optional) |
| Conceptual overlays (grids, callouts, map) | **Remotion/FFmpeg** motion graphics or composed stills |
| AI images | Only for mood/establishing frames; never for factual internal structures |

Rule: *factual mechanisms never come from generative image models.*

## Reusable engineering asset library (target layout)

```
assets/engineering/{electronics,mechanical,semiconductor,thermal}/
  symbols/          IEC/ANSI schematic symbols (Manim/SVG)
  models/           Blender primitives: gears, bearings, transistors, packages
  callouts/         label templates, scale bars, flow arrows
  presets/          the nine presets as .toml scene-spec bundles
```

## Production identity

VIDEOFORGE Engineering Visual System (motto: *"Show the mechanism."*).
Every export carries: title slate, episode code, and an attribution file when
external CC material is used. Voice is disclosed as synthetic when Piper is
used, per platform policies.
