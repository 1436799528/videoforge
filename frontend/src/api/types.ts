/** TypeScript contracts mirroring the backend API responses. */

export interface Project {
  id: number;
  name: string;
  slug: string;
  description: string;
  topic: string;
  video_type: "long_form" | "short_form";
  target_resolution: string;
  status: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface DashboardResponse {
  counts: {
    projects: number;
    scripts: number;
    media_assets: number;
    jobs: number;
    tasks: number;
    exports: number;
  };
  resources: {
    available_memory_mb: number;
    total_memory_mb: number;
    cpu_count: number;
    low_memory: boolean;
  };
  recent_projects: Array<Pick<Project, "id" | "name" | "status" | "video_type">>;
  recent_jobs: Array<{ id: number; name: string; status: string; progress: number; project_id: number }>;
}

export interface AgentInfo {
  name: string;
  display_name: string;
  description: string;
  stage: string;
  max_steps: number;
  agent_class: string;
  enabled: boolean;
  id: number | null;
}

export interface AgentHealth {
  agents: AgentInfo[];
  agent_count: number;
  resource_snapshot: DashboardResponse["resources"];
}

export interface SkillInfo {
  skill_id: string;
  name: string;
  description: string;
  skill_type: string;
  permissions: string[];
  version: string;
  enabled: boolean;
  persisted_id: number | null;
}

export interface SkillHealth {
  ffmpeg: { available: boolean; binary: string | null };
  ffprobe: { available: boolean; binary: string | null };
  piper: { available: boolean; binary: string | null };
  skills_registered: number;
  skills_disabled: string[];
  ollama: { available: boolean; models: string[]; base_url: string; error?: string };
}

export interface Script {
  id: number;
  project_id: number;
  title: string;
  topic: string;
  tone: string;
  language: string;
  content: string;
  word_count: number;
  status: string;
  model_used: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface Scene {
  id: number;
  index: number;
  title: string;
  description: string;
  narration: string;
  visual_notes: string;
  duration_seconds: number;
  status: string;
}

export interface ResearchSource {
  id: number;
  title: string;
  url: string;
  source_type: string;
  licence: string;
  snippet: string;
  retrieved_at: string | null;
}

export interface Trend {
  id: number;
  topic: string;
  platform: string;
  signal: string;
  score: number;
  observed_at: string | null;
}

export interface Voiceover {
  id: number;
  voice: string;
  engine: string;
  status: string;
  duration_seconds: number;
  scene_id: number | null;
  audio_path: string;
  created_at: string | null;
  text_preview: string;
}

export interface ExportRow {
  id: number;
  format: string;
  resolution: string;
  status: string;
  file_size_bytes: number;
  duration_seconds: number;
  checksum: string;
  created_at: string | null;
}

export interface MediaAsset {
  id: number;
  filename: string;
  source: string;
  licence: string;
  source_url: string;
  mime_type: string;
  width: number;
  height: number;
  duration_seconds: number;
  file_size_bytes: number;
  created_at: string | null;
}

export interface PipelineJobStatus {
  job: {
    id: number;
    project_id: number;
    name: string;
    status: string;
    progress: number;
    checkpoint: Record<string, unknown>;
    error: string;
    created_at: string | null;
    updated_at: string | null;
  };
  tasks: Array<{
    id: number;
    stage: string;
    agent: string;
    status: string;
    attempt_count: number;
    error: string;
    output: Record<string, unknown>;
  }>;
}

export interface LogRow {
  id: number;
  level: string;
  logger: string;
  message: string;
  project_id: number | null;
  created_at: string | null;
}
