import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Activity, Bot, Cpu, Play, ShieldCheck, TerminalSquare } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { ProjectPicker, useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/forms";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";

export function AgentMonitorPage() {
  const { toast } = useToast();
  const { projectId } = useActiveProject();
  const [instruction, setInstruction] = useState("");
  const [selectedAgent, setSelectedAgent] = useState<string>("research");
  const [lastResult, setLastResult] = useState<string>("");

  const agentsQuery = useQuery({ queryKey: ["agents"], queryFn: api.listAgents });
  const healthQuery = useQuery({
    queryKey: ["agents-health"],
    queryFn: api.agentHealth,
    refetchInterval: 10000,
  });

  const runAgent = useMutation({
    mutationFn: () =>
      api.runAgent(selectedAgent, {
        project_id: projectId as number,
        instruction: instruction.trim() || "run",
        inputs: {},
      }),
    onSuccess: (result) => {
      setLastResult(JSON.stringify(result, null, 2));
      toast(`Agent "${selectedAgent}" finished.`, "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Agent run failed.", "error"),
  });

  const agents = agentsQuery.data ?? [];
  const resources = healthQuery.data?.resource_snapshot;
  const memoryPct = resources && resources.total_memory_mb > 0
    ? Math.round(((resources.total_memory_mb - resources.available_memory_mb) / resources.total_memory_mb) * 100)
    : null;

  return (
    <div>
      <PageHeader
        title="Agent Monitor"
        description="Thirteen specialised agents, one memory-aware orchestrator. Inspect health, then invoke any agent directly with an instruction."
        action={<ProjectPicker />}
      />

      {/* Resource strip */}
      <Card className="mb-4">
        <CardContent className="flex flex-wrap items-center gap-6 py-3 text-xs text-studio-300">
          <span className="flex items-center gap-2"><Cpu className="h-4 w-4 text-ember-400" /> {resources?.cpu_count ?? "—"} logical cores</span>
          <span className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-ember-400" />
            {resources ? `${resources.available_memory_mb.toFixed(0)} MB free of ${resources.total_memory_mb.toFixed(0)} MB` : "memory…"}
            {memoryPct !== null && <span className="tabular-nums text-studio-500">({memoryPct}% used)</span>}
          </span>
          {resources?.low_memory && <Badge tone="warning">low-memory mode — concurrency throttled</Badge>}
          <span className="flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-emerald-500" /> No agent may execute unapproved shell commands</span>
          <span className="ml-auto text-studio-500">{healthQuery.data?.agent_count ?? agents.length} agents registered</span>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-5">
        {/* Agent roster */}
        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Bot className="h-4 w-4 text-ember-400" /> Roster</CardTitle>
            <CardDescription>Select an agent to invoke it below. Pipeline stages map 1:1 onto these agents.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-2 p-3 sm:grid-cols-2">
            {agents.map((agent) => (
              <button
                key={agent.name}
                onClick={() => setSelectedAgent(agent.name)}
                className={`rounded-lg border p-3 text-left transition ${
                  selectedAgent === agent.name
                    ? "border-ember-600/60 bg-ember-500/10"
                    : "border-studio-800 hover:border-studio-700"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold uppercase tracking-wide text-studio-100">{agent.display_name}</span>
                  <Badge tone={agent.enabled ? "success" : "neutral"}>{agent.enabled ? "enabled" : "disabled"}</Badge>
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] leading-snug text-studio-400">{agent.description}</p>
                <div className="mt-2 flex items-center gap-2 text-[10px] text-studio-500">
                  <span className="rounded bg-studio-800 px-1.5 py-0.5">{agent.stage}</span>
                  <span>max {agent.max_steps} steps</span>
                </div>
              </button>
            ))}
          </CardContent>
        </Card>

        {/* Direct invocation */}
        <div className="space-y-4 lg:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Invoke “{agents.find((a) => a.name === selectedAgent)?.display_name ?? selectedAgent}”</CardTitle>
              <CardDescription>Runs synchronously under the execution policy; output is persisted as production tasks.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <Field label="Instruction">
                <Textarea
                  value={instruction}
                  onChange={(e) => setInstruction(e.target.value)}
                  placeholder="e.g. find 5 CC-licensed reference images for wave-energy converters"
                  className="min-h-[96px]"
                />
              </Field>
              <Button
                className="w-full"
                onClick={() => runAgent.mutate()}
                disabled={projectId === null || runAgent.isPending || !instruction.trim()}
              >
                {runAgent.isPending ? <Spinner /> : <Play className="h-4 w-4" />} Run agent
              </Button>
            </CardContent>
          </Card>

          {lastResult && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm"><TerminalSquare className="h-4 w-4 text-sky-400" /> Last result</CardTitle>
              </CardHeader>
              <CardContent>
                <pre className="max-h-96 overflow-auto rounded-lg border border-studio-800 bg-studio-950 p-3 text-[10px] leading-relaxed text-studio-300">{lastResult}</pre>
              </CardContent>
            </Card>
          )}
          {!lastResult && projectId === null && (
            <EmptyState title="Select a project" hint="Agent invocations need a project context." />
          )}
        </div>
      </div>
    </div>
  );
}
