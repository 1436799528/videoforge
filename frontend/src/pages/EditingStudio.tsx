import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clapperboard, Loader2, Play, RefreshCw, RotateCcw, XCircle } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { ProjectPicker, useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/forms";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";

const STAGE_ORDER = [
  "research", "trend", "structure", "script", "scene",
  "media", "frame", "voice", "subtitle", "edit", "qa", "export",
];

function statusIcon(status: string) {
  if (status === "success" || status === "completed") return <CheckCircle2 className="h-4 w-4 text-emerald-500" />;
  if (status === "failed" || status === "error") return <XCircle className="h-4 w-4 text-red-500" />;
  if (status === "running") return <Loader2 className="h-4 w-4 animate-spin text-sky-400" />;
  return <div className="h-4 w-4 rounded-full border border-studio-700" />;
}

export function EditingStudioPage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const { projectId } = useActiveProject();

  const [trackedJobId, setTrackedJobId] = useState<number | null>(null);
  const [wordCount, setWordCount] = useState(600);
  const [resolution, setResolution] = useState<"720p" | "480p">("720p");
  const [voice, setVoice] = useState("en_US-lessac-medium");
  const [background, setBackground] = useState(true);

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.getProject(projectId as number),
    enabled: projectId !== null,
  });
  const dashboardQuery = useQuery({
    queryKey: ["dashboard"],
    queryFn: api.dashboard,
    refetchInterval: 8000,
  });
  const exportsQuery = useQuery({
    queryKey: ["exports", projectId],
    queryFn: () => api.listExports(projectId as number),
    enabled: projectId !== null,
  });

  const recentJobs = (dashboardQuery.data?.recent_jobs ?? []).filter(
    (job) => projectId === null || job.project_id === projectId,
  );

  // Auto-track the newest job for this project unless the user picked one.
  useEffect(() => {
    if (trackedJobId === null && recentJobs.length > 0) {
      setTrackedJobId(recentJobs[0].id);
    }
  }, [recentJobs, trackedJobId]);

  const jobQuery = useQuery({
    queryKey: ["pipeline-job", trackedJobId],
    queryFn: () => api.pipelineStatus(trackedJobId as number),
    enabled: trackedJobId !== null,
    refetchInterval: (query) => {
      const status = query.state.data?.job.status;
      return status === "running" || status === "queued" || status === "pending" ? 2000 : false;
    },
  });

  const runPipeline = useMutation({
    mutationFn: () => {
      const topic = projectQuery.data?.topic ?? projectQuery.data?.name ?? "explainer";
      return api.runPipeline({
        project_id: projectId as number,
        inputs: { topic, word_count: wordCount, target_scenes: 8, resolution, voice },
        background,
      });
    },
    onSuccess: (result) => {
      setTrackedJobId(result.job_id);
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast(`Pipeline job #${result.job_id} started${background ? " in the background" : ""}.`, "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Pipeline failed to start.", "error"),
  });

  const resume = useMutation({
    mutationFn: () => api.resumePipeline(trackedJobId as number),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pipeline-job", trackedJobId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast("Resume requested — retrying incomplete stages from the last checkpoint.", "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Resume failed.", "error"),
  });

  const job = jobQuery.data?.job;
  const tasks = jobQuery.data?.tasks ?? [];
  const sortedTasks = [...tasks].sort(
    (a, b) => STAGE_ORDER.indexOf(a.stage) - STAGE_ORDER.indexOf(b.stage),
  );
  const running = job?.status === "running" || job?.status === "queued" || job?.status === "pending";
  const latestExport = exportsQuery.data?.[0];

  return (
    <div>
      <PageHeader
        title="Editing Studio"
        description="Orchestrate the full production pipeline. Every stage is checkpointed — failed jobs resume without re-running finished work."
        action={<ProjectPicker />}
      />

      {projectId === null ? (
        <EmptyState title="Select a project" hint="The editing pipeline renders an MP4 for one project at a time." />
      ) : (
        <div className="grid gap-4 lg:grid-cols-5">
          {/* Run controls */}
          <div className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2"><Clapperboard className="h-4 w-4 text-ember-400" /> Render</CardTitle>
                <CardDescription>
                  Topic: <span className="text-studio-200">{projectQuery.data?.topic ?? "…"}</span>
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <Field label={`Script length: ${wordCount} words`}>
                  <input type="range" min={200} max={1500} step={50} value={wordCount} onChange={(e) => setWordCount(Number(e.target.value))} className="w-full accent-ember-500" />
                </Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Resolution">
                    <Select value={resolution} onChange={(e) => setResolution(e.target.value as "720p" | "480p")}>
                      <option value="720p">720p (1280×720)</option>
                      <option value="480p">480p (854×480)</option>
                    </Select>
                  </Field>
                  <Field label="Voice">
                    <Select value={voice} onChange={(e) => setVoice(e.target.value)}>
                      <option value="en_US-lessac-medium">Lessac (US)</option>
                      <option value="en_GB-alan-medium">Alan (UK)</option>
                    </Select>
                  </Field>
                </div>
                <label className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-studio-800 p-3 text-xs text-studio-300">
                  <span>
                    <span className="font-semibold text-studio-100">Background worker</span>
                    <br />Run stages in a persistent worker process; uncheck for inline execution.
                  </span>
                  <input type="checkbox" checked={background} onChange={(e) => setBackground(e.target.checked)} className="h-4 w-4 accent-ember-500" />
                </label>
                <Button className="w-full" size="lg" onClick={() => runPipeline.mutate()} disabled={runPipeline.isPending || running}>
                  {runPipeline.isPending ? <Spinner /> : <Play className="h-4 w-4" />}
                  {running ? "Pipeline running…" : "Run full pipeline"}
                </Button>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Recent jobs</CardTitle>
              </CardHeader>
              <CardContent className="space-y-1.5 p-2">
                {recentJobs.length === 0 && <p className="px-2 py-3 text-xs text-studio-500">No jobs for this project yet.</p>}
                {recentJobs.map((recent) => (
                  <button
                    key={recent.id}
                    onClick={() => setTrackedJobId(recent.id)}
                    className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition ${
                      recent.id === trackedJobId ? "border-ember-600/60 bg-ember-500/10" : "border-transparent hover:bg-studio-850"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-studio-100">Job #{recent.id} · {recent.name}</span>
                      <Badge tone={recent.status === "success" ? "success" : recent.status === "failed" ? "danger" : "info"}>{recent.status}</Badge>
                    </div>
                    <div className="mt-1 text-[10px] text-studio-500">{recent.progress}% complete</div>
                  </button>
                ))}
              </CardContent>
            </Card>
          </div>

          {/* Stage tracker */}
          <Card className="lg:col-span-3">
            <CardHeader className="flex-row items-center justify-between">
              <div>
                <CardTitle>
                  {job ? `Job #${job.id} — ${job.status}` : "No job selected"}
                </CardTitle>
                {job?.error && <CardDescription className="text-red-400">{job.error}</CardDescription>}
              </div>
              <div className="flex items-center gap-2">
                <Button variant="ghost" size="sm" onClick={() => jobQuery.refetch()} disabled={trackedJobId === null}>
                  <RefreshCw className="h-4 w-4" />
                </Button>
                {job?.status === "failed" && (
                  <Button variant="outline" size="sm" onClick={() => resume.mutate()} disabled={resume.isPending}>
                    {resume.isPending ? <Spinner /> : <RotateCcw className="h-4 w-4" />} Resume from checkpoint
                  </Button>
                )}
              </div>
            </CardHeader>
            <CardContent className="space-y-2">
              {trackedJobId === null ? (
                <EmptyState title="Nothing tracked yet" hint="Run the pipeline or pick a recent job." />
              ) : sortedTasks.length === 0 ? (
                <p className="text-xs text-studio-500">Waiting for the worker to register stage tasks…</p>
              ) : (
                sortedTasks.map((task) => (
                  <div key={task.id} className="flex items-center gap-3 rounded-lg border border-studio-800 bg-studio-850/40 px-3 py-2">
                    {statusIcon(task.status)}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 text-xs font-semibold capitalize text-studio-100">
                        {task.stage}
                        <span className="text-[10px] font-normal text-studio-500">{task.agent}</span>
                        {task.attempt_count > 1 && <Badge tone="warning">attempt {task.attempt_count}</Badge>}
                      </div>
                      {task.error && <p className="mt-0.5 line-clamp-2 text-[10px] text-red-400">{task.error}</p>}
                    </div>
                    <Badge tone={task.status === "success" ? "success" : task.status === "failed" ? "danger" : task.status === "running" ? "info" : "neutral"}>
                      {task.status}
                    </Badge>
                  </div>
                ))
              )}

              {latestExport && job?.status === "success" && (
                <div className="rounded-lg border border-emerald-800/50 bg-emerald-950/20 p-4">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-xs font-semibold text-emerald-400">Final render · {latestExport.resolution} · {latestExport.duration_seconds.toFixed(1)}s</span>
                    <a href={api.getExportUrl(latestExport.id)} download className="text-[11px] text-sky-400 hover:underline">Download MP4</a>
                  </div>
                  <video controls preload="metadata" src={api.getExportUrl(latestExport.id)} className="aspect-video w-full rounded-md border border-studio-800 bg-black" />
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
