import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { HeartPulse, ListPlus, Save, ScrollText, Settings as SettingsIcon, ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/forms";
import { Spinner, useToast } from "@/components/ui/toast";
import { formatRelative } from "@/lib/utils";

interface DraftRow {
  key: string;
  valueText: string;
  description: string;
  dirty: boolean;
  error: string;
}

export function SettingsPage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const settingsQuery = useQuery({ queryKey: ["settings"], queryFn: api.getSettings });
  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 15000,
  });
  const logsQuery = useQuery({
    queryKey: ["logs", 30],
    queryFn: () => api.listLogs({ limit: 30 }),
    refetchInterval: 10000,
  });

  const [drafts, setDrafts] = useState<DraftRow[]>([]);
  const [newKey, setNewKey] = useState("");
  const [newValue, setNewValue] = useState("{}");

  useEffect(() => {
    if (!settingsQuery.data) return;
    setDrafts(
      settingsQuery.data.map((row) => ({
        key: row.key,
        valueText: JSON.stringify(row.value, null, 2),
        description: row.description ?? "",
        dirty: false,
        error: "",
      })),
    );
  }, [settingsQuery.data]);

  const save = useMutation({
    mutationFn: (row: DraftRow) => api.putSetting(row.key, JSON.parse(row.valueText) as Record<string, unknown>, row.description),
    onSuccess: (_, row) => {
      queryClient.invalidateQueries({ queryKey: ["settings"] });
      toast(`Setting "${row.key}" saved.`, "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Invalid JSON — value must be an object.", "error"),
  });

  const addSetting = useMutation({
    mutationFn: () => api.putSetting(newKey.trim(), JSON.parse(newValue) as Record<string, unknown>, "user-defined setting"),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["settings"] });
      setNewKey("");
      setNewValue("{}");
      toast("Setting added.", "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Value must be a JSON object.", "error"),
  });

  const health = healthQuery.data as Record<string, unknown> | undefined;
  const resources = health?.resources as { available_memory_mb: number; total_memory_mb: number; cpu_count: number; low_memory: boolean } | undefined;

  return (
    <div>
      <PageHeader
        title="Settings"
        description="Runtime configuration persists in SQLite (the settings table) — nothing here lives only in memory."
      />

      <div className="grid gap-4 lg:grid-cols-5">
        <div className="space-y-4 lg:col-span-3">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><SettingsIcon className="h-4 w-4 text-ember-400" /> Configuration</CardTitle>
              <CardDescription>Values must be JSON objects, e.g. {`{"max_concurrency": 1}`}.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {drafts.map((draft, index) => (
                <div key={draft.key} className="rounded-lg border border-studio-800 bg-studio-850/40 p-3">
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <code className="text-xs font-semibold text-ember-400">{draft.key}</code>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={!draft.dirty || save.isPending}
                      onClick={() => save.mutate(draft)}
                    >
                      {save.isPending && save.variables?.key === draft.key ? <Spinner /> : <Save className="h-3.5 w-3.5" />} Save
                    </Button>
                  </div>
                  <Textarea
                    value={draft.valueText}
                    spellCheck={false}
                    className="min-h-[64px] font-mono text-[11px] leading-5"
                    onChange={(event) => {
                      const valueText = event.target.value;
                      setDrafts((rows) => rows.map((row, i) => (i === index ? { ...row, valueText, dirty: true, error: "" } : row)));
                    }}
                  />
                  {draft.description && <p className="mt-1 text-[10px] text-studio-500">{draft.description}</p>}
                </div>
              ))}
              {settingsQuery.isLoading && <div className="flex items-center gap-2 text-xs text-studio-400"><Spinner /> Loading settings…</div>}
              {!settingsQuery.isLoading && drafts.length === 0 && <p className="text-xs text-studio-500">No settings stored yet — add one below.</p>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm"><ListPlus className="h-4 w-4 text-sky-400" /> Add / overwrite setting</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-wrap items-end gap-3">
              <Field label="Key">
                <Input value={newKey} onChange={(e) => setNewKey(e.target.value)} placeholder="max_concurrency" className="w-48 font-mono text-xs" />
              </Field>
              <Field label="Value (JSON object)">
                <Input value={newValue} onChange={(e) => setNewValue(e.target.value)} className="w-64 font-mono text-xs" />
              </Field>
              <Button variant="outline" onClick={() => addSetting.mutate()} disabled={!newKey.trim() || addSetting.isPending}>
                {addSetting.isPending ? <Spinner /> : <ListPlus className="h-4 w-4" />} Put setting
              </Button>
            </CardContent>
          </Card>
        </div>

        <div className="space-y-4 lg:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm"><HeartPulse className="h-4 w-4 text-ember-400" /> Backend health</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1.5 text-xs text-studio-300">
              {health ? (
                <>
                  <div className="flex justify-between"><span className="text-studio-500">Status</span><Badge tone="success">{String(health.status)}</Badge></div>
                  <div className="flex justify-between"><span className="text-studio-500">App</span><span>{String(health.app)} v{String(health.version)}</span></div>
                  <div className="flex justify-between"><span className="text-studio-500">Database</span><span>{String(health.database)}</span></div>
                  <div className="flex justify-between"><span className="text-studio-500">Uptime</span><span>{String(health.uptime_seconds)}s</span></div>
                  {resources && (
                    <div className="flex justify-between"><span className="text-studio-500">Memory</span><span>{resources.available_memory_mb.toFixed(0)} MB free / {resources.total_memory_mb.toFixed(0)} MB · {resources.cpu_count} cores{resources.low_memory ? " · low-memory mode" : ""}</span></div>
                  )}
                </>
              ) : (
                <div className="flex items-center gap-2 text-studio-500"><Spinner /> Probing /api/health…</div>
              )}
              <p className="flex items-start gap-1.5 rounded-lg border border-studio-800 bg-studio-850/50 p-2.5 pt-2 text-[10px] leading-snug text-studio-500">
                <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" /> No credentials are ever served to the browser. API keys for optional paid services live in the backend .env only; this UI never sees them.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm"><ScrollText className="h-4 w-4 text-sky-400" /> Recent logs</CardTitle>
              <CardDescription>Structured log stream from the backend.</CardDescription>
            </CardHeader>
            <CardContent className="max-h-96 space-y-1 overflow-auto">
              {logsQuery.data && logsQuery.data.length > 0 ? (
                logsQuery.data.map((log) => (
                  <div key={log.id} className="rounded border border-studio-800/60 bg-studio-900/60 px-2 py-1.5 text-[10px]">
                    <span className={log.level === "ERROR" ? "font-bold text-red-400" : "font-bold text-studio-400"}>{log.level}</span>
                    <span className="ml-2 text-studio-500">{log.logger}</span>
                    <span className="ml-2 text-studio-500">{formatRelative(log.created_at)}</span>
                    <p className="mt-0.5 line-clamp-2 text-studio-300">{log.message}</p>
                  </div>
                ))
              ) : (
                <p className="text-xs text-studio-500">No log entries yet.</p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
