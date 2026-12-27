import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity, Bot, Box, CheckCircle2, CircleDashed, Clapperboard, Download, FileAudio,
  FolderCog, Hammer, Layers, Loader2, MonitorPlay, Music, Orbit, Palette, ScanEye,
  ShieldCheck, Sparkles, Trash2, Wrench, XCircle,
} from "lucide-react";
import { studio, type ScenePlan, type SceneRoute } from "@/api/studio";
import { ApiError } from "@/api/client";
import { useActiveProject } from "@/components/layout/ProjectPicker";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/forms";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";

const ENGINE_TONE: Record<string, "info" | "success" | "ember" | "warning"> = {
  hyperframes: "info",
  manim: "success",
  blender: "ember",
  media: "warning",
};

function StatusDot({ ok }: { ok: boolean }) {
  return ok
    ? <CheckCircle2 className="h-4 w-4 text-emerald-500" />
    : <XCircle className="h-4 w-4 text-red-500" />;
}

function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : error instanceof Error ? error.message : "Request failed";
}

/** Local execution-state machine used across the studio sections. */
type RunState = "idle" | "running" | "done" | "failed";

function useRunState() {
  const [state, setState] = useState<RunState>("idle");
  const [detail, setDetail] = useState<string | null>(null);
  return {
    state,
    detail,
    begin: () => { setState("running"); setDetail(null); },
    finish: (msg?: string) => { setState("done"); setDetail(msg ?? null); },
    fail: (msg: string) => { setState("failed"); setDetail(msg); },
    reset: () => { setState("idle"); setDetail(null); },
  };
}

function RunBadge({ state, detail }: { state: RunState; detail?: string | null }) {
  if (state === "idle") return null;
  const map = {
    running: { tone: "warning" as const, label: "running…" },
    done: { tone: "success" as const, label: "done" },
    failed: { tone: "danger" as const, label: "failed" },
  }[state as Exclude<RunState, "idle">];
  return (
    <span className="inline-flex items-center gap-2">
      {state === "running" && <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-400" />}
      <Badge tone={map.tone}>{map.label}</Badge>
      {detail && <span className="max-w-[420px] truncate text-[10px] text-studio-500" title={detail}>{detail}</span>}
    </span>
  );
}

export function AutonomousStudioPage() {
  const { projectId } = useActiveProject();
  const { toast } = useToast();
  const queryClient = useQueryClient();

  if (projectId === null) {
    return (
      <div>
        <PageHeader title="Autonomous Studio" description="Antigravity-style OBSERVE → PLAN → EXECUTE → VERIFY → REMEMBER loop, wired to real local tools." />
        <EmptyState title="No active project" hint="Select or create a project in the sidebar to drive the autonomous workflow." />
      </div>
    );
  }
  return <Studio projectId={projectId} toast={toast} queryClient={queryClient} />;
}

function Studio({ projectId, toast, queryClient }: {
  projectId: number;
  toast: ReturnType<typeof useToast>["toast"];
  queryClient: ReturnType<typeof useQueryClient>;
}) {
  const depQuery = useQuery({ queryKey: ["dependencies"], queryFn: studio.listDependencies });
  const qaQuery = useQuery({
    queryKey: ["qa-report", projectId],
    queryFn: () => studio.qaReport(projectId),
    retry: false,
  });
  const clipsQuery = useQuery({ queryKey: ["scene-clips", projectId], queryFn: () => studio.listSceneClips(projectId) });
  const skillsQuery = useQuery({ queryKey: ["agent-skills"], queryFn: studio.agentSkills });
  const styleQuery = useQuery({ queryKey: ["style-status", projectId], queryFn: () => studio.styleStatus(projectId) });

  const tools = depQuery.data?.tools ?? {};
  const toolEntries = Object.entries(tools);
  const available = toolEntries.filter(([, t]) => t.status === "available").length;

  // --- shared state across sections ---
  const [analysis, setAnalysis] = useState<Awaited<ReturnType<typeof studio.analyzeReference>> | null>(null);
  const [audioPath, setAudioPath] = useState("/home/user/videoforge/data/projects/" + projectId + "/audio/narration.wav");
  const [fromAudio, setFromAudio] = useState<Awaited<ReturnType<typeof studio.fromAudio>> | null>(null);
  const [assembly, setAssembly] = useState<Awaited<ReturnType<typeof studio.assemble>> | null>(null);

  // --- dependency actions ---
  const verify = useMutation({
    mutationFn: () => studio.verifyDependencies(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["dependencies"] });
      toast("Dependency verification complete — real verify commands were executed.", "success");
    },
    onError: (e) => toast(errorMessage(e), "error"),
  });
  const install = useMutation({
    mutationFn: ({ tool, allowLarge }: { tool: string; allowLarge: boolean }) =>
      studio.installDependency(tool, allowLarge),
    onSuccess: (_d, vars) => {
      queryClient.invalidateQueries({ queryKey: ["dependencies"] });
      toast(`Install of ${vars.tool} finished — verify output is recorded.`, "success");
    },
    onError: (e) => toast(errorMessage(e), "error"),
  });
  const uninstall = useMutation({
    mutationFn: (tool: string) => studio.uninstallDependency(tool),
    onSuccess: (_d, tool) => {
      queryClient.invalidateQueries({ queryKey: ["dependencies"] });
      toast(`${tool} uninstalled.`, "success");
    },
    onError: (e) => toast(errorMessage(e), "error"),
  });
  const bootstrap = useMutation({
    mutationFn: () => studio.bootstrapProject(projectId),
    onSuccess: () => toast("Project layout ensured (13 directories + config + licence ledger).", "success"),
    onError: (e) => toast(errorMessage(e), "error"),
  });

  // --- reference analysis ---
  const analyzeState = useRunState();
  const [referencePath, setReferencePath] = useState("/home/user/tools/synthetic_ref/gpu_reference.mp4");
  const runAnalysis = useMutation({
    mutationFn: () => studio.analyzeReference(projectId, referencePath, "tiny"),
    onMutate: () => analyzeState.begin(),
    onSuccess: (data) => {
      setAnalysis(data);
      analyzeState.finish(`${data.scenes.scene_count ?? "?"} scenes detected`);
      queryClient.invalidateQueries({ queryKey: ["style-status", projectId] });
      toast("Reference analysis written to the project (frames + JSON + Markdown).", "success");
    },
    onError: (e) => { analyzeState.fail(errorMessage(e)); toast(errorMessage(e), "error"); },
  });

  // --- style ---
  const styleState = useRunState();
  const [lastProfile, setLastProfile] = useState<string | null>(null);
  const generateStyle = useMutation({
    mutationFn: () => studio.generateStyle(projectId),
    onMutate: () => styleState.begin(),
    onSuccess: (data) => {
      setLastProfile(JSON.stringify(data.profile?.palette ?? {}, null, 2));
      styleState.finish(data.files.length + " style artefacts written");
      queryClient.invalidateQueries({ queryKey: ["style-status", projectId] });
      toast("Style profile generated — edit the guide, then approve.", "success");
    },
    onError: (e) => { styleState.fail(errorMessage(e)); toast(errorMessage(e), "error"); },
  });
  const approveStyle = useMutation({
    mutationFn: () => studio.approveStyle(projectId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["style-status", projectId] });
      toast("Style approved for this project.", "success");
    },
    onError: (e) => toast(errorMessage(e), "error"),
  });
  const [presetName, setPresetName] = useState("engineering-dark");
  const presetsQuery = useQuery({ queryKey: ["style-presets"], queryFn: studio.listPresets });
  const savePreset = useMutation({
    mutationFn: () => studio.savePreset(projectId, presetName),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["style-presets"] });
      toast(`Preset "${presetName}" saved — reusable across projects.`, "success");
    },
    onError: (e) => toast(errorMessage(e), "error"),
  });
  const applyPreset = useMutation({
    mutationFn: (slug: string) => studio.applyPreset(projectId, slug),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["style-status", projectId] });
      toast("Preset applied to project.", "success");
    },
    onError: (e) => toast(errorMessage(e), "error"),
  });

  // --- audio-first pipeline ---
  const audioState = useRunState();
  const [title, setTitle] = useState("GPU Explainer");
  const runFromAudio = useMutation({
    mutationFn: () => studio.fromAudio(projectId, audioPath, title),
    onMutate: () => audioState.begin(),
    onSuccess: (data) => {
      setFromAudio(data);
      audioState.finish(`${data.duration_seconds.toFixed(1)} s · ${data.scenes.length} scenes`);
      toast("Narration transcribed, scenes planned and routed.", "success");
    },
    onError: (e) => { audioState.fail(errorMessage(e)); toast(errorMessage(e), "error"); },
  });

  // --- scene router ---
  const routeState = useRunState();
  const [routes, setRoutes] = useState<{ routes: SceneRoute[]; engine_counts: Record<string, number> } | null>(null);
  const runRouter = useMutation({
    mutationFn: () => {
      const scenes = fromAudio?.scenes ?? [];
      if (!scenes.length) throw new ApiError(422, "Run the from-audio pipeline first.");
      return studio.routeScenes(scenes);
    },
    onMutate: () => routeState.begin(),
    onSuccess: (data) => { setRoutes(data); routeState.finish(JSON.stringify(data.engine_counts)); },
    onError: (e) => { routeState.fail(errorMessage(e)); toast(errorMessage(e), "error"); },
  });

  // --- hyperframes console ---
  const hfState = useRunState();
  const [hfSpec, setHfSpec] = useState(
    JSON.stringify({ kind: "bars", name: "roofline-metrics", duration: 6, title: "MEMORY WALL VS COMPUTE ROOF",
      kicker: "VIDEOFORGE · ENGINEERING", bars: [
        { label: "DRAM BANDWIDTH", value: 62 },
        { label: "SM OCCUPANCY", value: 81 },
        { label: "RIDGE POINT", value: 47 },
      ] }, null, 2),
  );
  const [hfReport, setHfReport] = useState<Awaited<ReturnType<typeof studio.renderHyperframes>> | null>(null);
  const [hfRender, setHfRender] = useState(true);
  const runHyperframes = useMutation({
    mutationFn: () => {
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(hfSpec);
      } catch (err) {
        throw new ApiError(422, `Spec is not valid JSON: ${(err as Error).message}`);
      }
      return studio.renderHyperframes(projectId, parsed, hfRender);
    },
    onMutate: () => hfState.begin(),
    onSuccess: (data) => {
      setHfReport(data);
      hfState.finish(data.render?.verified_duration_seconds
        ? `${data.render.verified_duration_seconds.toFixed(1)} s verified`
        : "render skipped");
      toast("HyperFrames pipeline complete (lint → check → render).", "success");
    },
    onError: (e) => {
      hfState.fail(errorMessage(e));
      const detail = errorMessage(e);
      toast(detail, "error");
    },
  });

  // --- assembly ---
  const assembleState = useRunState();
  const runAssembly = useMutation({
    mutationFn: () => studio.assemble(projectId, "GPU_Explainer_final.mp4"),
    onMutate: () => assembleState.begin(),
    onSuccess: (data) => {
      setAssembly(data);
      assembleState.finish(`${data.output_duration_seconds.toFixed(1)} s · ${data.engine_summary ? Object.entries(data.engine_summary).map(([k, v]) => `${v}×${k}`).join(" + ") : ""}`);
      queryClient.invalidateQueries({ queryKey: ["qa-report", projectId] });
      queryClient.invalidateQueries({ queryKey: ["scene-clips", projectId] });
      toast("Assembly complete and QA-verified on disk.", "success");
    },
    onError: (e) => { assembleState.fail(errorMessage(e)); toast(errorMessage(e), "error"); },
  });

  // --- autonomy session ---
  const autonomyState = useRunState();
  const [autonomyResult, setAutonomyResult] = useState<Awaited<ReturnType<typeof studio.startAutonomy>> | null>(null);
  const autonomySessionId = autonomyResult?.id ?? null;
  const autonomyQuery = useQuery({
    queryKey: ["autonomy-session", autonomySessionId],
    queryFn: () => studio.getAutonomySession(autonomySessionId as string),
    enabled: !!autonomySessionId,
    refetchInterval: (query) => {
      const status = String((query.state.data as { status?: string } | undefined)?.status ?? "");
      return status === "completed" || status === "failed" ? false : 2000;
    },
  });
  const runAutonomy = useMutation({
    mutationFn: () => studio.startAutonomy("reference_study", {
      project_id: projectId,
      reference: referencePath,
      whisper_model: "tiny",
    }, ["install:none", "network:none", "external:none"]),
    onMutate: () => autonomyState.begin(),
    onSuccess: (data) => {
      setAutonomyResult(data);
      autonomyState.finish(`session ${String(data.id).slice(0, 8)}… — ${data.status}`);
    },
    onError: (e) => { autonomyState.fail(errorMessage(e)); toast(errorMessage(e), "error"); },
  });

  const session = autonomyQuery.data ?? autonomyResult;

  const gathered = useMemo(() => ({
    analysis,
    fromAudio,
    routes,
    hfReport,
    assembly: assembly ?? qaQuery.data ?? null,
  }), [analysis, fromAudio, routes, hfReport, assembly, qaQuery.data]);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Autonomous Studio"
        description="Antigravity-style workflow on real local tools only — OBSERVE → PLAN → EXECUTE → VERIFY → REMEMBER. Installs, network and publishing are approval-gated; reference media must be user-owned or authorised."
      />

      {/* 0 · overview strip */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Card className="p-4">
          <div className="flex items-center gap-2 text-[10px] uppercase tracking-widest text-studio-500"><Wrench className="h-3.5 w-3.5" /> Toolchain</div>
          <div className="mt-1 text-2xl font-extrabold text-studio-100">{available}<span className="text-sm text-studio-500">/{toolEntries.length || "…"}</span></div>
          <div className="text-[10px] text-studio-500">verified available{depQuery.data?.checked_at ? ` · checked ${new Date(depQuery.data.checked_at).toLocaleTimeString()}` : ""}</div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-2 text-[10px] uppercase tracking-widest text-studio-500"><ScanEye className="h-3.5 w-3.5" /> Analysis</div>
          <div className="mt-1 text-lg font-bold text-studio-100">{analysis ? `${analysis.scenes.scene_count} scenes` : "—"}</div>
          <div className="text-[10px] text-studio-500">{analysis ? `camera: ${analysis.camera?.class ?? "?"} · ${analysis.composition?.palette_hex?.length ?? 0} swatches` : "no reference analysed yet"}</div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-2 text-[10px] uppercase tracking-widest text-studio-500"><Palette className="h-3.5 w-3.5" /> Style</div>
          <div className="mt-1 text-lg font-bold text-studio-100">{styleQuery.data?.exists ? "Generated" : "Not yet"}</div>
          <div className="text-[10px] text-studio-500">{styleQuery.data?.files ? Object.values(styleQuery.data.files).filter(Boolean).length : 0}/6 artefacts on disk</div>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-2 text-[10px] uppercase tracking-widest text-studio-500"><Clapperboard className="h-3.5 w-3.5" /> Assembly</div>
          <div className="mt-1 text-lg font-bold text-studio-100">{gathered.assembly?.output_duration_seconds != null ? `${gathered.assembly.output_duration_seconds.toFixed(1)} s` : "—"}</div>
          <div className="text-[10px] text-studio-500">{gathered.assembly?.engine_summary ? Object.entries(gathered.assembly.engine_summary).map(([k, v]) => `${v}× ${k}`).join(" + ") : "no final MP4 yet"}</div>
        </Card>
      </div>

      {/* 1 · dependency manager */}
      <Card>
        <CardHeader className="flex-row items-center justify-between gap-4">
          <div>
            <CardTitle className="flex items-center gap-2"><Wrench className="h-4 w-4 text-ember-400" /> Dependency Manager</CardTitle>
            <CardDescription>Twelve real toolchains. “Install” is approval-gated; downloads &gt; 100 MB need the explicit allow-large flag. Nothing is simulated — verify runs the actual binary.</CardDescription>
          </div>
          <div className="flex shrink-0 gap-2">
            <Button variant="outline" size="sm" onClick={() => verify.mutate()} disabled={verify.isPending}>
              {verify.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />} Verify all
            </Button>
            <Button variant="outline" size="sm" onClick={() => bootstrap.mutate()} disabled={bootstrap.isPending}>
              <FolderCog className="h-4 w-4" /> Bootstrap layout
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {depQuery.isLoading && <Spinner />}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] uppercase tracking-widest text-studio-500">
                <tr><th className="pb-2 pr-3">Tool</th><th className="pb-2 pr-3">Status</th><th className="pb-2 pr-3">Version / detail</th><th className="pb-2 pr-3">Purpose</th><th className="pb-2">Action</th></tr>
              </thead>
              <tbody>
                {toolEntries.map(([name, info]) => {
                  const ok = info.status === "available";
                  return (
                    <tr key={name} className="border-t border-studio-800/60">
                      <td className="py-1.5 pr-3 font-semibold text-studio-100">{name}
                        {info.large && <Badge tone="warning" className="ml-2">large</Badge>}
                        <span className="ml-2 text-[9px] uppercase text-studio-600">{info.profile}</span>
                      </td>
                      <td className="py-1.5 pr-3"><span className="inline-flex items-center gap-1.5"><StatusDot ok={ok} /><span className={ok ? "text-emerald-400" : "text-red-400"}>{info.status}</span></span></td>
                      <td className="max-w-[280px] truncate py-1.5 pr-3 font-mono text-[10px] text-studio-400" title={info.version ?? info.detail}>{info.version ?? info.detail ?? "—"}</td>
                      <td className="max-w-[260px] truncate py-1.5 pr-3 text-studio-500" title={info.purpose}>{info.purpose ?? ""}</td>
                      <td className="py-1.5">
                        {info.installable !== false ? (
                          <div className="flex gap-1">
                            {!ok && (
                              <Button size="sm" variant="outline" onClick={() => install.mutate({ tool: name, allowLarge: !!info.large })} disabled={install.isPending} title={info.large ? "Large download — approved via this explicit click" : "Install (approved)"}>
                                <Hammer className="h-3.5 w-3.5" /> Install
                              </Button>
                            )}
                            {ok && (
                              <Button size="sm" variant="ghost" onClick={() => { if (window.confirm(`Uninstall ${name}? This only removes VIDEOFORGE-managed installs.`)) uninstall.mutate(name); }} disabled={uninstall.isPending} title="Uninstall">
                                <Trash2 className="h-3.5 w-3.5" />
                              </Button>
                            )}
                          </div>
                        ) : <span className="text-[10px] text-studio-600">manual / system</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        {/* 2 · reference analysis */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><ScanEye className="h-4 w-4 text-ember-400" /> Reference Analysis <RunBadge state={analyzeState.state} detail={analyzeState.detail} /></CardTitle>
            <CardDescription>Only user-owned or authorised reference media. Frames, palette, pacing, camera and loudness are measured locally — no protected content is fetched.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Field label="Reference file (absolute path)">
              <Input value={referencePath} onChange={(e) => setReferencePath(e.target.value)} spellCheck={false} className="font-mono text-xs" />
            </Field>
            <Button onClick={() => runAnalysis.mutate()} disabled={runAnalysis.isPending}>
              {runAnalysis.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <ScanEye className="h-4 w-4" />} Analyse reference
            </Button>
            {analysis && (
              <div className="rounded-lg border border-studio-800 bg-studio-850/50 p-3 text-xs">
                <div className="grid grid-cols-2 gap-2 text-studio-300">
                  <span>Duration <b className="text-studio-100">{analysis.file.duration_seconds?.toFixed(1)} s</b></span>
                  <span>Resolution <b className="text-studio-100">{analysis.video.width}×{analysis.video.height}</b></span>
                  <span>Scenes <b className="text-studio-100">{analysis.scenes.scene_count} · median {analysis.scenes.median_scene_seconds?.toFixed(1)} s</b></span>
                  <span>Camera <b className="text-studio-100">{analysis.camera?.class ?? "—"}</b></span>
                  <span>Loudness <b className="text-studio-100">{analysis.audio?.loudness_lufs ?? "—"} LUFS</b></span>
                  <span>Words <b className="text-studio-100">{analysis.transcript?.word_count ?? 0}</b></span>
                </div>
                <div className="mt-2 flex items-center gap-2">
                  <span className="text-studio-500">Palette</span>
                  {(analysis.composition?.palette_hex ?? []).slice(0, 6).map((hex) => (
                    <span key={hex} title={hex} className="h-5 w-8 rounded border border-studio-700" style={{ background: hex }} />
                  ))}
                </div>
                {analysis.analysis_markdown && <div className="mt-2 truncate text-[10px] text-studio-500" title={analysis.analysis_markdown}>notes → {analysis.analysis_markdown}</div>}
              </div>
            )}
          </CardContent>
        </Card>

        {/* 3 · style studio */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Palette className="h-4 w-4 text-ember-400" /> Style Studio <RunBadge state={styleState.state} detail={styleState.detail} /></CardTitle>
            <CardDescription>Analysis → measured palette + pacing → STYLE_GUIDE.md + 5 JSON profiles. Edit, then approve. Approved styles become reusable presets — never a universal default.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={() => generateStyle.mutate()} disabled={generateStyle.isPending}>
                {generateStyle.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />} Generate from analysis
              </Button>
              <Button variant="outline" onClick={() => approveStyle.mutate()} disabled={approveStyle.isPending}>
                <ShieldCheck className="h-4 w-4" /> Approve style
              </Button>
              <span className="text-[10px] text-studio-500">{styleQuery.data?.exists ? "style present on disk" : "not generated yet"}</span>
            </div>
            {lastProfile && (
              <pre className="max-h-36 overflow-auto rounded-lg border border-studio-800 bg-studio-950 p-3 font-mono text-[10px] text-studio-300">{lastProfile}</pre>
            )}
            <div className="flex items-end gap-2 border-t border-studio-800 pt-3">
              <Field label="Save approved style as preset">
                <Input value={presetName} onChange={(e) => setPresetName(e.target.value)} className="font-mono text-xs" spellCheck={false} />
              </Field>
              <Button variant="outline" onClick={() => savePreset.mutate()} disabled={savePreset.isPending || !presetName.trim()}>Save preset</Button>
            </div>
            <div className="flex flex-wrap gap-2">
              {(Array.isArray(presetsQuery.data) ? presetsQuery.data : []).map((preset) => (
                <button key={preset.slug} onClick={() => applyPreset.mutate(preset.slug)}
                        className="rounded-lg border border-studio-700 bg-studio-850 px-3 py-1.5 text-left text-[11px] text-studio-200 transition hover:border-ember-500 hover:text-ember-300"
                        title={`Apply preset from project #${preset.source_project}`}>
                  <span className="font-semibold">{preset.name}</span>
                  <span className="block text-[9px] text-studio-500">from project #{preset.source_project}</span>
                </button>
              ))}
              {(!Array.isArray(presetsQuery.data) || presetsQuery.data.length === 0) && <span className="text-[10px] text-studio-600">No presets saved yet.</span>}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        {/* 4 · audio-first pipeline */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><FileAudio className="h-4 w-4 text-ember-400" /> Audio-First Pipeline <RunBadge state={audioState.state} detail={audioState.detail} /></CardTitle>
            <CardDescription>MODE A — your own narration in, finished video out. Piper/Edge-TTS or a voice note both work; the file must exist on disk. Whisper transcribes, scenes are grouped ≤ 11 s, subtitles embedded as mov_text.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Field label="Narration WAV/MP3 (absolute path)">
              <Input value={audioPath} onChange={(e) => setAudioPath(e.target.value)} spellCheck={false} className="font-mono text-xs" />
            </Field>
            <Field label="Working title">
              <Input value={title} onChange={(e) => setTitle(e.target.value)} />
            </Field>
            <Button onClick={() => runFromAudio.mutate()} disabled={runFromAudio.isPending}>
              {runFromAudio.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Music className="h-4 w-4" />} Import → transcribe → plan scenes
            </Button>
            {fromAudio && (
              <div className="rounded-lg border border-studio-800 bg-studio-850/50 p-3 text-xs">
                <div className="flex flex-wrap items-center gap-3 text-studio-300">
                  <span>Duration <b className="text-studio-100">{fromAudio.duration_seconds.toFixed(1)} s</b></span>
                  <span>Words <b className="text-studio-100">{fromAudio.transcript.word_count ?? 0}</b></span>
                  <span>Scenes <b className="text-studio-100">{fromAudio.scenes.length}</b></span>
                  <span className="truncate text-[10px] text-studio-500" title={fromAudio.srt}>srt → {fromAudio.srt.split("/").pop()}</span>
                </div>
                <div className="mt-2 max-h-44 space-y-1 overflow-y-auto">
                  {fromAudio.scenes.map((scene: ScenePlan) => (
                    <div key={scene.id} className="flex items-center gap-2 rounded border border-studio-800/60 bg-studio-900/40 px-2 py-1">
                      <span className="w-14 shrink-0 font-mono text-[9px] text-studio-500">{scene.start.toFixed(1)}–{scene.end.toFixed(1)}s</span>
                      <Badge tone={ENGINE_TONE[scene.kind === "equation" ? "manim" : "hyperframes"] ?? "info"} className="shrink-0">{scene.kind}</Badge>
                      <span className="truncate text-[10px] text-studio-300" title={scene.narration}>{scene.narration}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* 5 · scene router */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Layers className="h-4 w-4 text-ember-400" /> Multi-Engine Scene Router <RunBadge state={routeState.state} detail={routeState.detail} /></CardTitle>
            <CardDescription>Deterministic keyword → engine routing with availability fallback. Manim = exact math, Blender = 3D mechanisms, HyperFrames = text/charts, media = b-roll. Overrides must be documented.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Button onClick={() => runRouter.mutate()} disabled={runRouter.isPending} variant="outline">
              {runRouter.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Orbit className="h-4 w-4" />} Route current scene plan
            </Button>
            {!fromAudio && <p className="text-[11px] text-studio-600">Run the audio-first pipeline to produce scenes, then route them.</p>}
            {routes && (
              <div className="space-y-1">
                <div className="flex gap-2 text-[10px] text-studio-400">
                  {Object.entries(routes.engine_counts).map(([engine, count]) => (
                    <span key={engine} className="rounded border border-studio-800 bg-studio-900 px-2 py-0.5 font-mono">{count}× {engine}</span>
                  ))}
                </div>
                {routes.routes.map((route: SceneRoute, i: number) => (
                  <div key={i} className="flex items-start gap-2 rounded border border-studio-800/60 bg-studio-900/40 px-2 py-1.5 text-[10px]">
                    <Badge tone={ENGINE_TONE[route.engine] ?? "info"} className="mt-0.5 shrink-0">{route.engine}</Badge>
                    <div className="min-w-0">
                      <div className="truncate text-studio-200" title={route.scene}>{route.scene}</div>
                      <div className="text-studio-500" title={route.reason}>{route.reason}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* 6 · hyperframes console */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><MonitorPlay className="h-4 w-4 text-ember-400" /> HyperFrames Console <RunBadge state={hfState.state} detail={hfState.detail} /></CardTitle>
            <CardDescription>Real <code className="text-[10px]">npx hyperframes lint|check|render</code> via argv (no shell). Compositions are offline HTML + vendored GSAP. The MP4 counts only when ffprobe can read it.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Textarea value={hfSpec} onChange={(e) => setHfSpec(e.target.value)} rows={9} spellCheck={false} className="font-mono text-[10px]" />
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={() => runHyperframes.mutate()} disabled={runHyperframes.isPending}>
                {runHyperframes.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <MonitorPlay className="h-4 w-4" />} Lint → check → render
              </Button>
              <label className="flex cursor-pointer items-center gap-2 text-[11px] text-studio-300">
                <input type="checkbox" checked={hfRender} onChange={(e) => setHfRender(e.target.checked)} className="accent-amber-500" />
                actually render (uncheck = lint/check only)
              </label>
            </div>
            {hfReport && (
              <div className="rounded-lg border border-studio-800 bg-studio-850/50 p-3 text-[11px]">
                <div className="flex flex-wrap gap-3">
                  <span className="inline-flex items-center gap-1.5"><StatusDot ok={hfReport.lint.ok} /> lint</span>
                  <span className="inline-flex items-center gap-1.5"><StatusDot ok={hfReport.check.ok} /> check</span>
                  <span className="inline-flex items-center gap-1.5"><StatusDot ok={!!hfReport.render.ok} /> render{hfReport.render.quality ? ` (${hfReport.render.quality})` : ""}</span>
                  {hfReport.render.verified_duration_seconds != null && (
                    <span className="text-studio-300">ffprobe: <b className="text-studio-100">{hfReport.render.verified_duration_seconds.toFixed(2)} s</b></span>
                  )}
                </div>
                {hfReport.render.output && <div className="mt-1 truncate text-[10px] text-studio-500" title={hfReport.render.output}>→ {hfReport.render.output}</div>}
                {hfReport.render.output_tail && <pre className="mt-2 max-h-24 overflow-auto font-mono text-[9px] text-studio-500">{hfReport.render.output_tail}</pre>}
              </div>
            )}
          </CardContent>
        </Card>

        {/* 7 · autonomy loop */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Bot className="h-4 w-4 text-ember-400" /> Autonomous Loop <RunBadge state={autonomyState.state} detail={session ? `${session.status}` : null} /></CardTitle>
            <CardDescription>Bounded OBSERVE → PLAN → EXECUTE → VERIFY → REMEMBER. No free-form shell: every step is a structured tool with an explicit approval gate. Sessions persist to disk.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="rounded-lg border border-studio-800 bg-studio-850/50 p-3 text-[11px] text-studio-400">
              <div className="font-semibold text-studio-200">Goal: <span className="text-ember-400">reference_study</span></div>
              <div className="mt-1">Observes the reference at <span className="font-mono text-[10px]">{referencePath.split("/").pop()}</span>, plans the analysis → style → scene route pipeline, executes, verifies artifacts on disk, and remembers to project memory. Install/network/publish approvals are denied by default.</div>
            </div>
            <Button onClick={() => runAutonomy.mutate()} disabled={runAutonomy.isPending} variant="outline">
              {runAutonomy.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Orbit className="h-4 w-4" />} Start reference_study session
            </Button>
            {session && (
              <div className="rounded-lg border border-studio-800 bg-studio-900/50 p-3">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[10px] text-studio-500">{session.id}</span>
                  <Badge tone={session.status === "completed" ? "success" : session.status === "failed" ? "danger" : "warning"}>{session.status}</Badge>
                </div>
                <ol className="mt-2 space-y-1">
                  {(session.steps ?? []).map((step, i) => {
                    const Icon = step.outcome === "ok" ? CheckCircle2
                      : step.outcome === "failed" ? XCircle
                      : step.outcome === "degraded" ? CircleDashed
                      : CircleDashed;
                    const tone = step.outcome === "ok" ? "text-emerald-500"
                      : step.outcome === "failed" ? "text-red-500" : "text-amber-400";
                    const detail = typeof step.detail === "object" && step.detail !== null
                      ? JSON.stringify(step.detail)
                      : String(step.detail ?? "");
                    return (
                      <li key={i} className="flex items-center gap-2 text-[11px]">
                        <Icon className={`h-3.5 w-3.5 ${tone} shrink-0`} />
                        <span className="w-16 shrink-0 font-mono text-[9px] uppercase text-studio-500">{step.phase}</span>
                        <span className="w-32 shrink-0 truncate font-mono text-[10px] text-studio-400" title={step.name}>{step.name}</span>
                        <span className="truncate text-[10px] text-studio-500" title={detail}>{detail}</span>
                      </li>
                    );
                  })}
                </ol>
                {session.error && <div className="mt-2 text-[10px] text-red-400">{String(session.error)}</div>}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        {/* 8 · assembly & QA */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Clapperboard className="h-4 w-4 text-ember-400" /> Assembly &amp; QA <RunBadge state={assembleState.state} detail={assembleState.detail} /></CardTitle>
            <CardDescription>Normalise every scene to 30 fps / 1920×1080, freeze-pad tails, concat, mux narration + mov_text subtitles. Auto-map assigns equation-kind scenes to manim_* clips; mismatch fails loudly.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={() => runAssembly.mutate()} disabled={runAssembly.isPending}>
                {runAssembly.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />} Assemble final MP4
              </Button>
              <span className="text-[10px] text-studio-500">requires narration + scene clips in the project</span>
            </div>
            <div className="text-[10px] text-studio-500">Scene clips on disk ({clipsQuery.data?.clips.length ?? 0}):</div>
            <div className="max-h-28 space-y-0.5 overflow-y-auto font-mono text-[9px] text-studio-500">
              {(clipsQuery.data?.clips ?? []).map((clip) => (
                <div key={clip.name} className="flex justify-between gap-2">
                  <span className="truncate">{clip.name}</span>
                  <span>{clip.duration_seconds?.toFixed(1) ?? "?"}s</span>
                </div>
              ))}
            </div>
            {gathered.assembly && (
              <div className="rounded-lg border border-studio-800 bg-studio-850/50 p-3 text-[11px] text-studio-300">
                <div className="flex flex-wrap gap-3">
                  <span>Duration <b className="text-studio-100">{gathered.assembly.output_duration_seconds?.toFixed(1)} s</b></span>
                  <span>QA <b className={gathered.assembly.qa?.ok ? "text-emerald-400" : "text-red-400"}>{gathered.assembly.qa?.ok ? "pass" : "fail"}</b></span>
                  <span>Video <b className="text-studio-100">{gathered.assembly.qa?.has_video ? "yes" : "no"}</b></span>
                  <span>Audio <b className="text-studio-100">{gathered.assembly.qa?.has_audio ? "yes" : "no"}</b></span>
                </div>
                {gathered.assembly.output_sha256 && <div className="mt-1 font-mono text-[9px] text-studio-500">sha256 {gathered.assembly.output_sha256.slice(0, 32)}…</div>}
                {gathered.assembly.output && <div className="mt-0.5 truncate text-[9px] text-studio-500" title={gathered.assembly.output}>{gathered.assembly.output}</div>}
              </div>
            )}
          </CardContent>
        </Card>

        {/* 9 · agent skills catalogue */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Box className="h-4 w-4 text-ember-400" /> Agent Skills (.agents/skills)</CardTitle>
            <CardDescription>Persistent, versioned SKILL.md playbooks the autonomous loop may invoke. Each declares purpose, preconditions, exact commands and failure handling.</CardDescription>
          </CardHeader>
          <CardContent>
            {skillsQuery.isLoading && <Spinner />}
            {skillsQuery.data && skillsQuery.data.length === 0 && <p className="text-[11px] text-studio-600">No SKILL.md files discovered at the configured path.</p>}
            <div className="max-h-72 space-y-1.5 overflow-y-auto">
              {(Array.isArray(skillsQuery.data) ? skillsQuery.data : []).map((skill) => (
                <div key={skill.name} className="rounded-lg border border-studio-800 bg-studio-850/50 px-3 py-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-bold text-ember-300">{skill.name}</span>
                    <span className="text-[9px] text-studio-600">{(skill.bytes / 1024).toFixed(1)} KB</span>
                  </div>
                  <p className="mt-0.5 line-clamp-2 text-[10px] text-studio-400" title={skill.description}>{skill.description}</p>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* footer note */}
      <div className="flex items-center gap-2 rounded-lg border border-studio-800 bg-studio-900/50 px-4 py-2 text-[10px] text-studio-500">
        <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
        <span><span className="text-studio-300">Local-first, approval-gated.</span> Installs, large downloads, external publishing and spending are never performed without your explicit approval. Reference analysis only runs on files you own or are authorised to use. Every render shown here is a real file verified by ffprobe — there is no simulated progress anywhere in this section.</span>
      </div>
    </div>
  );
}
