/** Typed client for the Autonomous Studio routes (/api/studio namespace).
 *  These endpoints drive the Antigravity-style autonomous workflow:
 *  OBSERVE → PLAN → EXECUTE → VERIFY → REMEMBER, always against real local
 *  tools — never a simulation. */

import { ApiError } from "./client";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = await response.json();
    } catch {
      detail = response.statusText;
    }
    throw new ApiError(
      response.status,
      typeof detail === "object" && detail !== null && "detail" in detail
        ? String((detail as { detail?: unknown }).detail)
        : typeof detail === "string"
          ? detail
          : `Request failed (${response.status})`,
      detail,
    );
  }
  return (await response.json()) as T;
}

// --- dependencies (spec §3) ---
export type DependencyInfo = {
  status: "available" | "missing" | "outdated" | "blocked" | "error" | string;
  version?: string;
  detail?: string;
  profile?: string;
  purpose?: string;
  large?: boolean;
  installable?: boolean;
  docs?: string;
  checked_at?: string;
};
export type DependencyState = {
  checked_at?: string;
  tools?: Record<string, DependencyInfo>;
  [key: string]: unknown;
};

// --- reference analysis (spec §4) ---
export type ReferenceAnalysis = {
  file: { name: string; duration_seconds?: number };
  video: { width?: number; height?: number; fps?: number };
  scenes: { scene_count?: number; median_scene_seconds?: number; cuts?: number[] };
  camera?: { class?: string };
  composition?: { palette_hex?: string[] };
  audio?: { loudness_lufs?: number | null; true_peak_dbtp?: number | null };
  transcript?: { word_count?: number | null; error?: string | null };
  analysis_json?: string;
  analysis_markdown?: string;
  frames_extracted?: string[];
};

// --- style (spec §5) ---
export type StyleStatus = {
  project_id: number;
  style_dir: string;
  files: Record<string, boolean>;
  exists: boolean;
  style_approved?: boolean;
};
export type StyleGenerateResult = {
  project_id: number;
  style_dir: string;
  files: string[];
  profile: { palette?: Record<string, unknown>; pacing?: Record<string, unknown>; [key: string]: unknown };
};
export type StylePreset = { name: string; slug: string; source_project: number; created_at: string };

// --- scenes / router (spec §9) ---
export type ScenePlan = {
  id: string;
  title: string;
  narration: string;
  start: number;
  end: number;
  duration: number;
  kind: string;
};
export type SceneRoute = {
  scene: string;
  engine_requested: string;
  engine: string;
  reason: string;
  availability?: Record<string, string>;
};
export type FromAudioResult = {
  project_id: number;
  audio: string;
  duration_seconds: number;
  transcript: { word_count?: number; segments?: unknown[]; error?: string | null };
  srt: string;
  scenes: ScenePlan[];
  routes: SceneRoute[];
};

// --- hyperframes (spec §7) ---
export type HyperFramesReport = {
  project_id: number;
  scene_dir: string;
  composition: string;
  lint: { ok: boolean; output_tail: string };
  check: { ok: boolean; output_tail: string };
  render: {
    ok?: boolean;
    skipped?: string;
    quality?: string;
    output?: string;
    verified_duration_seconds?: number;
    duration_ms?: number;
    output_tail?: string;
  };
};

// --- autonomy (spec §1) ---
export type AutonomyStep = {
  phase: string;
  name: string;
  outcome: "ok" | "degraded" | "failed" | string;
  detail?: unknown;
  ts?: string;
};
export type AutonomySession = {
  id: string;
  goal: string;
  status: string;
  current_phase?: string;
  steps: AutonomyStep[];
  params?: Record<string, unknown>;
  approved?: string[];
  error?: string | null;
  created_at?: string;
  [key: string]: unknown;
};

// --- assembly & QA (spec §8/§10/§13) ---
export type SceneClip = { name: string; path: string; duration_seconds: number | null };
export type AssemblyManifest = {
  project_id: number;
  output: string;
  output_sha256?: string;
  output_duration_seconds: number;
  engine_summary?: Record<string, number>;
  assembly_seconds_wall?: number;
  qa?: { ok?: boolean; has_video?: boolean; has_audio?: boolean; [key: string]: unknown };
  scenes?: Array<Record<string, unknown>>;
  [key: string]: unknown;
};

// --- agent skills (spec §6) ---
export type AgentSkill = { name: string; path: string; description: string; bytes: number };

export const studio = {
  // dependencies
  listDependencies: () => request<DependencyState>("/dependencies"),
  verifyDependencies: (tools?: string[]) =>
    request<Record<string, DependencyInfo>>("/dependencies/verify", {
      method: "POST",
      body: JSON.stringify({ tools: tools ?? null }),
    }),
  installDependency: (tool: string, allowLarge: boolean) =>
    request<Record<string, unknown>>("/dependencies/install", {
      method: "POST",
      body: JSON.stringify({ tools: [tool], approved: true, allow_large: allowLarge }),
    }),
  uninstallDependency: (tool: string) =>
    request<Record<string, unknown>>("/dependencies/uninstall", {
      method: "POST",
      body: JSON.stringify({ tools: [tool], approved: true }),
    }),
  bootstrapProject: (projectId: number) =>
    request<Record<string, unknown>>(`/projects/${projectId}/bootstrap`, { method: "POST" }),

  // reference analysis + style
  analyzeReference: (projectId: number, reference: string, whisperModel = "tiny") =>
    request<ReferenceAnalysis>(`/projects/${projectId}/references/analyze`, {
      method: "POST",
      body: JSON.stringify({ reference, whisper_model: whisperModel }),
    }),
  styleStatus: (projectId: number) => request<StyleStatus>(`/projects/${projectId}/style`),
  generateStyle: (projectId: number, referenceAnalysis?: string) =>
    request<StyleGenerateResult>(`/projects/${projectId}/style/generate`, {
      method: "POST",
      body: JSON.stringify({ reference_analysis: referenceAnalysis ?? null }),
    }),
  approveStyle: (projectId: number) =>
    request<{ project_id: number; style_approved: boolean }>(`/projects/${projectId}/style/approve`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  listPresets: () => request<StylePreset[]>("/styles/presets"),
  savePreset: (projectId: number, name: string) =>
    request<{ preset: StylePreset; path: string }>("/styles/presets/save", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, name }),
    }),
  applyPreset: (projectId: number, preset: string) =>
    request<Record<string, unknown>>(`/projects/${projectId}/style/apply`, {
      method: "POST",
      body: JSON.stringify({ preset, force: false }),
    }),

  // audio-first pipeline + routing
  fromAudio: (projectId: number, audioPath: string, title: string) =>
    request<FromAudioResult>("/pipeline/from-audio", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, audio_path: audioPath, title, whisper_model: "tiny" }),
    }),
  routeScenes: (scenes: ScenePlan[]) =>
    request<{ routes: SceneRoute[]; engine_counts: Record<string, number> }>("/scenes/route", {
      method: "POST",
      body: JSON.stringify({ scenes }),
    }),

  // hyperframes console
  renderHyperframes: (projectId: number, spec: Record<string, unknown>, render = true) =>
    request<HyperFramesReport>("/hyperframes/render", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, spec, render }),
    }),

  // autonomy
  startAutonomy: (goal: string, params: Record<string, unknown>, approved: string[]) =>
    request<AutonomySession>("/autonomy/sessions", {
      method: "POST",
      body: JSON.stringify({ goal, params, approved }),
    }),
  getAutonomySession: (sessionId: string) => request<AutonomySession>(`/autonomy/sessions/${sessionId}`),

  // assembly + QA
  listSceneClips: (projectId: number) =>
    request<{ project_id: number; clips: SceneClip[] }>(`/projects/${projectId}/scene-clips`),
  qaReport: (projectId: number) => request<AssemblyManifest>(`/projects/${projectId}/qa-report`),
  assemble: (projectId: number, outputName: string) =>
    request<AssemblyManifest>(`/projects/${projectId}/assemble`, {
      method: "POST",
      body: JSON.stringify({ output_name: outputName, whisper_model: "tiny" }),
    }),

  // agent skills catalogue
  agentSkills: () => request<AgentSkill[]>("/agent-skills"),
};
