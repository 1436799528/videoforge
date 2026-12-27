/** Thin, typed API client. The browser never sees credentials. */

import type {
  AgentHealth,
  AgentInfo,
  DashboardResponse,
  ExportRow,
  LogRow,
  MediaAsset,
  PipelineJobStatus,
  Project,
  ResearchSource,
  Scene,
  Script,
  SkillHealth,
  SkillInfo,
  Trend,
  Voiceover,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public body?: unknown,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    headers: {
      "Content-Type": "application/json",
      "Accept": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!response.ok) {
    let body: unknown;
    try {
      body = await response.json();
    } catch {
      body = undefined;
    }
    const message =
      (body as { error?: { message?: string } } | undefined)?.error?.message ??
      (typeof body === "object" && body !== null && "detail" in body
        ? String((body as { detail?: unknown }).detail)
        : response.statusText);
    throw new ApiError(response.status, message, body);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const api = {
  // Health & dashboard
  health: () => request<Record<string, unknown>>("/health"),
  dashboard: () => request<DashboardResponse>("/dashboard"),

  // Projects
  createProject: (payload: {
    name: string;
    topic: string;
    description?: string;
    video_type: "long_form" | "short_form";
    target_resolution?: "720p" | "480p";
  }) => request<Project>("/projects", { method: "POST", body: JSON.stringify(payload) }),
  listProjects: () => request<Project[]>("/projects"),
  getProject: (id: number) => request<Project>(`/projects/${id}`),
  deleteProject: (id: number) => request<void>(`/projects/${id}`, { method: "DELETE" }),

  // Assets & uploads
  listAssets: (projectId: number) => request<MediaAsset[]>(`/projects/${projectId}/assets`),
  getAssetFileUrl: (id: number) => `/api/assets/${id}/file`,
  uploadAsset: async (projectId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`/api/projects/${projectId}/assets/upload`, {
      method: "POST",
      body: form,
    });
    if (!response.ok) {
      let message = response.statusText;
      try {
        const body = await response.json();
        message = body?.detail ?? message;
      } catch {
        /* keep statusText */
      }
      throw new ApiError(response.status, String(message));
    }
    return (await response.json()) as { id: number; filename: string; file_size_bytes: number; checksum: string };
  },

  // Pipeline
  runPipeline: (payload: {
    project_id?: number;
    project?: {
      name: string;
      topic: string;
      video_type: "long_form" | "short_form";
    };
    inputs: {
      topic: string;
      word_count?: number;
      target_scenes?: number;
      tone?: string;
      language?: string;
      urls?: string[];
      sources?: Array<{ title: string; content: string; licence?: string }>;
      youtube_query?: string;
      resolution?: "720p" | "480p";
      voice?: string;
      download_commons?: boolean;
      media_dir?: string;
    };
    background?: boolean;
  }) => request<{ project_id: number; job_id: number; status: string }>(
    "/pipeline/run",
    { method: "POST", body: JSON.stringify(payload) },
  ),
  pipelineStatus: (jobId: number) => request<PipelineJobStatus>(`/pipeline/jobs/${jobId}`),
  resumePipeline: (jobId: number) =>
    request<Record<string, unknown>>(`/pipeline/jobs/${jobId}/resume`, { method: "POST" }),

  // Agents
  listAgents: () => request<AgentInfo[]>("/agents"),
  agentHealth: () => request<AgentHealth>("/agents/health"),
  runAgent: (name: string, payload: { project_id: number; instruction: string; inputs: Record<string, unknown> }) =>
    request<Record<string, unknown>>(`/agents/${name}/run`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Scripts
  listScripts: (projectId: number) => request<Script[]>(`/projects/${projectId}/scripts`),
  generateScript: (projectId: number, payload: { topic: string; tone?: string; language?: string; word_count?: number }) =>
    request<Record<string, unknown>>(`/projects/${projectId}/scripts/generate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getScript: (id: number) => request<Script>(`/scripts/${id}`),
  updateScript: (id: number, payload: { content: string; title?: string }) =>
    request<Script>(`/scripts/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  listScenes: (scriptId: number) => request<Scene[]>(`/scripts/${scriptId}/scenes`),
  generateScenes: (scriptId: number, targetScenes = 8) =>
    request<Record<string, unknown>>(
      `/scripts/${scriptId}/scenes/generate?target_scenes=${targetScenes}`,
      { method: "POST" },
    ),

  // Research & trends
  listResearch: (projectId: number) => request<ResearchSource[]>(`/projects/${projectId}/research`),
  runResearch: (projectId: number, payload: { topic: string; urls: string[]; sources: Array<{ title: string; content: string; licence?: string }> }) =>
    request<Record<string, unknown>>(`/projects/${projectId}/research/run`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listTrends: (projectId: number) => request<Trend[]>(`/projects/${projectId}/trends`),

  // Voice & subtitles
  listVoiceovers: (projectId: number) => request<Voiceover[]>(`/projects/${projectId}/voiceovers`),
  generateVoiceover: (projectId: number, payload: { text?: string; script_id?: number; voice?: string }) =>
    request<Record<string, unknown>>(`/projects/${projectId}/voiceovers/generate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getVoiceoverUrl: (id: number) => `/api/voiceovers/${id}/file`,
  getSubtitles: (projectId: number) =>
    request<{ srt: string; srt_path: string }>(`/projects/${projectId}/subtitles`),

  // Exports
  listExports: (projectId: number) => request<ExportRow[]>(`/projects/${projectId}/exports`),
  getExportUrl: (id: number) => `/api/exports/${id}/file`,

  // Skills
  listSkills: () => request<SkillInfo[]>("/skills"),
  skillsHealth: () => request<SkillHealth>("/skills/health"),
  toggleSkill: (skillId: string, enabled: boolean) =>
    request<{ skill_id: string; enabled: boolean }>(`/skills/${skillId}/toggle`, {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),

  // System
  listLogs: (params?: { project_id?: number; limit?: number }) => {
    const search = new URLSearchParams();
    if (params?.project_id) search.set("project_id", String(params.project_id));
    if (params?.limit) search.set("limit", String(params.limit));
    const query = search.toString();
    return request<LogRow[]>(`/logs${query ? `?${query}` : ""}`);
  },
  getSettings: () => request<Array<{ key: string; value: Record<string, unknown>; description: string }>>("/settings"),
  putSetting: (key: string, value: Record<string, unknown>, description = "") =>
    request<{ key: string; value: Record<string, unknown> }>("/settings", {
      method: "PUT",
      body: JSON.stringify({ key, value, description }),
    }),
};
