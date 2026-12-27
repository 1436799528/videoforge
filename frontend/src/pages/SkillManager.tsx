import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Hammer, KeyRound, ShieldCheck, Wrench, XCircle } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/forms";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";
import { Table, Td, Th } from "@/components/ui/table";

function HealthRow({ label, ok, detail }: { label: string; ok: boolean; detail?: string | null }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-lg border border-studio-800 bg-studio-850/40 px-3 py-2">
      <span className="flex items-center gap-2 text-xs text-studio-200">
        {ok ? <CheckCircle2 className="h-4 w-4 text-emerald-500" /> : <XCircle className="h-4 w-4 text-red-500" />}
        {label}
      </span>
      <span className="max-w-[55%] truncate text-[10px] text-studio-500" title={detail ?? ""}>{detail ?? (ok ? "available" : "unavailable")}</span>
    </div>
  );
}

export function SkillManagerPage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const skillsQuery = useQuery({ queryKey: ["skills"], queryFn: api.listSkills });
  const healthQuery = useQuery({
    queryKey: ["skills-health"],
    queryFn: api.skillsHealth,
    refetchInterval: 15000,
  });

  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => api.toggleSkill(id, enabled),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["skills"] });
      queryClient.invalidateQueries({ queryKey: ["skills-health"] });
      toast(`Skill "${result.skill_id}" ${result.enabled ? "enabled" : "disabled"}.`, "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Toggle failed.", "error"),
  });

  const skills = skillsQuery.data ?? [];
  const health = healthQuery.data;

  return (
    <div>
      <PageHeader
        title="Skill Manager"
        description="Dynamic, permissioned skill registry. Disabled skills cannot be invoked by any agent — enforcement lives in the execution policy, not the UI."
      />

      <div className="grid gap-4 lg:grid-cols-3">
        {/* Toolchain health */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Wrench className="h-4 w-4 text-ember-400" /> Toolchain</CardTitle>
            <CardDescription>Local binaries detected on PATH or via imageio-ffmpeg.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <HealthRow label="FFmpeg" ok={health?.ffmpeg.available ?? false} detail={health?.ffmpeg.binary} />
            <HealthRow label="FFprobe" ok={health?.ffprobe.available ?? false} detail={health?.ffprobe.binary} />
            <HealthRow label="Piper TTS" ok={health?.piper.available ?? false} detail={health?.piper.binary} />
            <HealthRow
              label="Ollama"
              ok={health?.ollama.available ?? false}
              detail={health?.ollama.available ? `${health.ollama.models.length} model(s) · ${health.ollama.base_url}` : health?.ollama.error ?? "not reachable"}
            />
            <div className="rounded-lg border border-studio-800 bg-studio-850/40 px-3 py-2 text-[10px] text-studio-500">
              <span className="flex items-center gap-1.5"><KeyRound className="h-3.5 w-3.5 text-emerald-500" /> No skill requires a paid API key. Wikimedia Commons and local models are the default path.</span>
              <span className="mt-1.5 flex items-center gap-1.5"><ShieldCheck className="h-3.5 w-3.5 text-emerald-500" /> Execution policy: only skills in the registry, only with their declared permissions.</span>
            </div>
          </CardContent>
        </Card>

        {/* Registry table */}
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-center justify-between">
            <div>
              <CardTitle>Registered skills ({skills.length})</CardTitle>
              <CardDescription>{health?.skills_registered ?? "—"} active · persisted toggles survive restarts.</CardDescription>
            </div>
            <Hammer className="h-5 w-5 text-studio-600" />
          </CardHeader>
          <CardContent className="p-0">
            {skills.length === 0 ? (
              <EmptyState title="No skills loaded" hint="The registry populates on backend start." />
            ) : (
              <Table>
                <thead>
                  <tr><Th>Skill</Th><Th>Type</Th><Th>Permissions</Th><Th>On</Th></tr>
                </thead>
                <tbody>
                  {skills.map((skill) => (
                    <tr key={skill.skill_id} className={skill.enabled ? "" : "opacity-60"}>
                      <Td>
                        <div className="max-w-[220px]">
                          <div className="truncate text-xs font-semibold text-studio-100">{skill.name}</div>
                          <div className="line-clamp-2 text-[10px] leading-snug text-studio-500">{skill.description}</div>
                          <div className="mt-0.5 text-[9px] uppercase tracking-wider text-studio-600">v{skill.version} · {skill.skill_id}</div>
                        </div>
                      </Td>
                      <Td><Badge tone="info">{skill.skill_type}</Badge></Td>
                      <Td>
                        <div className="flex max-w-[200px] flex-wrap gap-1">
                          {skill.permissions.map((permission) => (
                            <span key={permission} className="rounded bg-studio-800 px-1.5 py-0.5 text-[9px] text-studio-300">{permission}</span>
                          ))}
                        </div>
                      </Td>
                      <Td>
                        {toggle.isPending && toggle.variables?.id === skill.skill_id ? (
                          <Spinner />
                        ) : (
                          <Switch
                            checked={skill.enabled}
                            onCheckedChange={(enabled) => toggle.mutate({ id: skill.skill_id, enabled })}
                            aria-label={`Toggle ${skill.name}`}
                          />
                        )}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
