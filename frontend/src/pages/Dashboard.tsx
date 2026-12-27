import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  CircleDashed,
  Clapperboard,
  Cpu,
  Download,
  FileText,
  FolderOpen,
  Image,
  ListChecks,
  MemoryStick,
} from "lucide-react";
import { api } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/forms";
import { formatBytes, formatRelative } from "@/lib/utils";

const KPIS = [
  { key: "projects", label: "Projects", icon: FolderOpen },
  { key: "scripts", label: "Scripts", icon: FileText },
  { key: "media_assets", label: "Media assets", icon: Image },
  { key: "tasks", label: "Tasks executed", icon: ListChecks },
  { key: "exports", label: "Exports", icon: Download },
] as const;

export function DashboardPage() {
  const { data, isLoading } = useQuery({ queryKey: ["dashboard"], queryFn: api.dashboard, refetchInterval: 10000 });
  const counts = data?.counts;

  return (
    <div>
      <PageHeader
        title="Studio Dashboard"
        description="Your local-first autonomous video production at a glance."
        action={
          <Link to="/projects/new" className="btn-primary">
            New production <ArrowRight className="h-4 w-4" />
          </Link>
        }
      />

      {/* KPIs */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {KPIS.map(({ key, label, icon: Icon }) => (
          <Card key={key} className="p-4">
            <div className="flex items-center justify-between text-studio-400">
              <span className="text-[11px] font-semibold uppercase tracking-wider">{label}</span>
              <Icon className="h-4 w-4 text-ember-400" />
            </div>
            <div className="mt-2 text-2xl font-bold tabular-nums text-studio-100">
              {counts ? counts[key] : "—"}
            </div>
          </Card>
        ))}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        {/* Resource monitor */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Cpu className="h-4 w-4 text-ember-400" /> Resources</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {data ? (
              <>
                <div>
                  <div className="mb-1 flex items-center justify-between text-xs text-studio-400">
                    <span className="flex items-center gap-1.5"><MemoryStick className="h-3.5 w-3.5" /> Available memory</span>
                    <span className="tabular-nums text-studio-200">
                      {data.resources.available_memory_mb.toFixed(0)} / {data.resources.total_memory_mb.toFixed(0)} MB
                    </span>
                  </div>
                  <Progress value={(data.resources.available_memory_mb / data.resources.total_memory_mb) * 100} />
                  <p className="mt-1.5 text-[11px] text-studio-500">
                    {data.resources.low_memory
                      ? "Low memory — the platform serialises work and prefers small models automatically."
                      : "Healthy — concurrency is capped conservatively for long renders."}
                  </p>
                </div>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div className="rounded-lg border border-studio-800 bg-studio-850/60 p-3">
                    <div className="text-[11px] uppercase tracking-wider text-studio-500">CPU threads</div>
                    <div className="mt-0.5 text-lg font-semibold">{data.resources.cpu_count}</div>
                  </div>
                  <div className="rounded-lg border border-studio-800 bg-studio-850/60 p-3">
                    <div className="text-[11px] uppercase tracking-wider text-studio-500">Target</div>
                    <div className="mt-0.5 text-lg font-semibold">720p</div>
                  </div>
                </div>
              </>
            ) : (
              <p className="text-sm text-studio-500">Loading resource snapshot…</p>
            )}
          </CardContent>
        </Card>

        {/* Recent projects */}
        <Card>
          <CardHeader>
            <CardTitle>Recent Projects</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            {data && data.recent_projects.length > 0 ? (
              <ul className="divide-y divide-studio-800/70">
                {data.recent_projects.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <div className="truncate text-sm font-medium text-studio-100">{p.name}</div>
                      <div className="text-[11px] uppercase tracking-wider text-studio-500">
                        #{p.id} · {p.video_type === "long_form" ? "Long-form" : "Short-form"}
                      </div>
                    </div>
                    <Badge tone={p.status === "completed" ? "success" : p.status === "failed" ? "danger" : "ember"}>
                      {p.status}
                    </Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="px-5 py-6 text-sm text-studio-500">
                No projects yet. <Link to="/projects/new" className="text-ember-400 hover:underline">Create your first production →</Link>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Recent jobs */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Clapperboard className="h-4 w-4 text-ember-400" /> Recent Jobs</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {data && data.recent_jobs.length > 0 ? (
              data.recent_jobs.map((job) => (
                <div key={job.id} className="rounded-lg border border-studio-800 bg-studio-850/60 p-3">
                  <div className="flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="truncate text-xs font-semibold text-studio-200">#{job.id} {job.name}</div>
                      <div className="text-[10px] uppercase tracking-wider text-studio-500">project #{job.project_id}</div>
                    </div>
                    {job.status === "success" ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                    ) : job.status === "failed" ? (
                      <span className="text-[10px] font-bold uppercase text-red-400">failed</span>
                    ) : (
                      <CircleDashed className="h-4 w-4 shrink-0 animate-spin text-ember-400" />
                    )}
                  </div>
                  <div className="mt-2">
                    <Progress value={job.progress} />
                  </div>
                </div>
              ))
            ) : (
              <p className="text-sm text-studio-500">No jobs yet. Run a pipeline from Editing Studio or Project Creation.</p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Quick actions */}
      <div className="mt-4 grid gap-3 md:grid-cols-3">
        {[
          { to: "/research", title: "1 · Research", hint: "Gather sources, CC-licensed media and trend signals", icon: "🔍" },
          { to: "/scripts", title: "2 · Script", hint: "Generate or edit the narration — save keeps it in the database", icon: "✍️" },
          { to: "/edit", title: "3 · Produce", hint: "One click: scenes → voice → subtitles → 720p MP4 with QA", icon: "🎬" },
        ].map((item) => (
          <Link key={item.to} to={item.to} className="group rounded-xl border border-studio-800 bg-studio-900/60 p-4 transition hover:border-ember-600/50 hover:bg-studio-850">
            <div className="text-lg">{item.icon}</div>
            <div className="mt-1.5 text-sm font-semibold text-studio-100 group-hover:text-ember-400">{item.title}</div>
            <div className="mt-0.5 text-xs leading-relaxed text-studio-500">{item.hint}</div>
          </Link>
        ))}
      </div>

      <div className="mt-4 flex items-center gap-2 text-[11px] text-studio-600">
        <Bot className="h-3.5 w-3.5" /> Pipeline: research → script → scenes → voice → subtitles → edit → QA → MP4.
        Checkpointed; failed stages can resume from the Agent Monitor.
      </div>
    </div>
  );
}
