/**
 * Smoke tests: every routed page renders without crashing, against a mocked /api.
 * This verifies the component tree mounts — it does NOT replace real browser QA.
 */
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "@/App";

const canned: Record<string, unknown> = {
  "/api/dashboard": {
    counts: { projects: 1, scripts: 1, media_assets: 2, jobs: 1, tasks: 11, exports: 1 },
    resources: { available_memory_mb: 1024, total_memory_mb: 2048, cpu_count: 2, low_memory: false },
    recent_projects: [{ id: 1, name: "Tidal Energy Explainer", status: "draft", video_type: "long_form" }],
    recent_jobs: [{ id: 1, name: "Autonomous pipeline", status: "success", progress: 100, project_id: 1 }],
  },
  "/api/health": { status: "ok", app: "VIDEOFORGE AI", version: "0.1.0", uptime_seconds: 42, database: "sqlite", resources: { available_memory_mb: 1024, total_memory_mb: 2048, cpu_count: 2, low_memory: false } },
  "/api/projects": [
    { id: 1, name: "Tidal Energy Explainer", slug: "tidal-energy-explainer", description: "demo", topic: "tidal energy", video_type: "long_form", target_resolution: "720p", status: "draft", created_at: "2026-12-26T00:00:00", updated_at: "2026-12-26T00:00:00" },
  ],
  "/api/projects/1": { id: 1, name: "Tidal Energy Explainer", slug: "tidal-energy-explainer", description: "demo", topic: "tidal energy", video_type: "long_form", target_resolution: "720p", status: "draft", created_at: null, updated_at: null },
  "/api/projects/1/scripts": [
    { id: 1, project_id: 1, title: "Tidal Energy", topic: "tidal energy", tone: "informative", language: "en", content: "# Tidal Energy\n\nContent.", word_count: 3, status: "draft", model_used: "fallback:template", created_at: null, updated_at: null },
  ],
  "/api/scripts/1": { id: 1, project_id: 1, title: "Tidal Energy", topic: "tidal energy", tone: "informative", language: "en", content: "# Tidal Energy\n\nContent.", word_count: 3, status: "draft", model_used: "fallback:template", created_at: null, updated_at: null },
  "/api/scripts/1/scenes": [
    { id: 1, index: 0, title: "Cold open", description: "hook", narration: "What if…", visual_notes: "moon over sea", duration_seconds: 12.5, status: "planned" },
  ],
  "/api/projects/1/research": [
    { id: 1, title: "NOAA tides", url: "https://tidesandcurrents.noaa.gov/", source_type: "url", licence: "public domain", snippet: "…", retrieved_at: null },
  ],
  "/api/projects/1/trends": [
    { id: 1, topic: "tidal energy", platform: "local", signal: "keyword", score: 55, observed_at: null },
  ],
  "/api/projects/1/assets": [
    { id: 1, filename: "turbine.jpg", source: "commons", licence: "CC BY-SA 4.0", source_url: "https://commons.wikimedia.org/wiki/File:turbine.jpg", mime_type: "image/jpeg", width: 1280, height: 720, duration_seconds: 0, file_size_bytes: 12345, created_at: null },
  ],
  "/api/projects/1/voiceovers": [
    { id: 1, voice: "en_US-lessac-medium", engine: "fallback", status: "success", duration_seconds: 14.6, scene_id: 1, audio_path: "/tmp/v.wav", created_at: null, text_preview: "What if…" },
  ],
  "/api/projects/1/exports": [
    { id: 1, format: "mp4", resolution: "720p", status: "success", file_size_bytes: 1708997, duration_seconds: 94.85, checksum: "7aaf7b90", created_at: "2026-12-26T12:00:00" },
  ],
  "/api/projects/1/subtitles": { srt: "1\n00:00:00,000 --> 00:00:02,000\nHello\n", srt_path: "/tmp/subtitles.srt" },
  "/api/pipeline/jobs/1": {
    job: { id: 1, project_id: 1, name: "Autonomous pipeline", status: "success", progress: 100, checkpoint: {}, error: "", created_at: null, updated_at: null },
    tasks: [{ id: 1, stage: "script", agent: "scriptwriting", status: "success", attempt_count: 1, error: "", output: {} }],
  },
  "/api/agents": [
    { name: "research", display_name: "Research", description: "Gathers sources", stage: "research", max_steps: 3, agent_class: "ResearchAgent", enabled: true, id: 1 },
    { name: "scriptwriting", display_name: "Scriptwriting", description: "Writes the script", stage: "script", max_steps: 2, agent_class: "ScriptwritingAgent", enabled: true, id: 2 },
  ],
  "/api/agents/health": {
    agents: [
      { name: "research", display_name: "Research", description: "Gathers sources", stage: "research", max_steps: 3, agent_class: "ResearchAgent", enabled: true, id: 1 },
    ],
    agent_count: 2,
    resource_snapshot: { available_memory_mb: 1024, total_memory_mb: 2048, cpu_count: 2, low_memory: false },
  },
  "/api/skills": [
    { skill_id: "ffmpeg.render", name: "FFmpeg Render", description: "Renders video", skill_type: "ffmpeg", permissions: ["exec"], version: "1.0.0", enabled: true, persisted_id: 1 },
  ],
  "/api/skills/health": {
    ffmpeg: { available: true, binary: "/usr/bin/ffmpeg" },
    ffprobe: { available: false, binary: null },
    piper: { available: false, binary: null },
    skills_registered: 5,
    skills_disabled: [],
    ollama: { available: false, models: [], base_url: "http://localhost:11434", error: "connection refused" },
  },
  "/api/settings": [{ key: "max_concurrency", value: { value: 1 }, description: "memory-aware concurrency cap" }],
  "/api/dependencies": { "checked_at": null, "tools": {
    "ffmpeg": { "status": "available", "version": "n9.0.2", "profile": "core", "purpose": "assembly", "installable": true, "large": false },
    "ollama": { "status": "missing", "detail": "connection refused", "profile": "ai", "purpose": "local LLM" },
  } },
  "/api/projects/1/style": { "project_id": 1, "style_dir": "/x/style", "files": { "STYLE_GUIDE.md": true }, "exists": true },
  "/api/projects/1/scene-clips": { "project_id": 1, "clips": [] },
  "/api/projects/1/qa-report": { "project_id": 1, "output": "/x/final.mp4", "output_duration_seconds": 58.9, "engine_summary": { "hyperframes": 4, "manim": 2 }, "qa": { "ok": true, "has_video": true, "has_audio": true } },
  "/api/styles/presets": [],
  "/api/agent-skills": [],
  "/api/logs": [
    { id: 1, level: "INFO", logger: "videoforge.api", message: "api started", project_id: null, created_at: "2026-12-26T00:00:00" },
  ],
};

beforeEach(() => {
  window.localStorage.clear();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const path = url.replace(/^https?:\/\/[^/]+/, "");
      const body = canned[path] ?? (path.startsWith("/api/pipeline/jobs/") ? canned["/api/pipeline/jobs/1"] : {});
      return new Response(JSON.stringify(body), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ROUTES: Array<[string, string]> = [
  ["/", "Studio Dashboard"],
  ["/projects/new", "Project Creation"],
  ["/research", "Research Centre"],
  ["/scripts", "Script Editor"],
  ["/scenes", "Scene Planner"],
  ["/media", "Media Library"],
  ["/voice", "Voice Studio"],
  ["/edit", "Editing Studio"],
  ["/agents", "Agent Monitor"],
  ["/skills", "Skill Manager"],
  ["/studio", "Autonomous Studio"],
  ["/exports", "Export Centre"],
  ["/settings", "Settings"],
];

describe("routed pages mount against a mocked API", () => {
  for (const [route, expected] of ROUTES) {
    it(`renders ${route}`, async () => {
      window.location.hash = `#${route}`;
      render(<App />);
      await waitFor(() => expect(screen.getAllByText(expected).length).toBeGreaterThan(0), { timeout: 4000 });
    });
  }
});
