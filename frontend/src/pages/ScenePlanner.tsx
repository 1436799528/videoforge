import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clapperboard, ImageIcon, Layers, Wand2 } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { ProjectPicker, useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/forms";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";
import { formatDuration } from "@/lib/utils";

export function ScenePlannerPage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const { projectId } = useActiveProject();
  const [scriptId, setScriptId] = useState<number | null>(null);
  const [targetScenes, setTargetScenes] = useState(8);

  const scriptsQuery = useQuery({
    queryKey: ["scripts", projectId],
    queryFn: () => api.listScripts(projectId as number),
    enabled: projectId !== null,
  });

  useEffect(() => {
    if (scriptId === null && scriptsQuery.data && scriptsQuery.data.length > 0) {
      setScriptId(scriptsQuery.data[0].id);
    }
  }, [scriptsQuery.data, scriptId]);

  const scenesQuery = useQuery({
    queryKey: ["scenes", scriptId],
    queryFn: () => api.listScenes(scriptId as number),
    enabled: scriptId !== null,
  });

  const generate = useMutation({
    mutationFn: () => api.generateScenes(scriptId as number, targetScenes),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["scenes", scriptId] });
      toast(`Planned ${(result as { scene_count?: number }).scene_count ?? ""} scenes.`, "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Scene planning failed.", "error"),
  });

  const total = (scenesQuery.data ?? []).reduce((sum, scene) => sum + (scene.duration_seconds || 0), 0);

  return (
    <div>
      <PageHeader
        title="Scene Planner"
        description="Deterministic script→scene breakdown. Each scene carries narration, visual notes and an estimated runtime."
        action={<ProjectPicker />}
      />

      {projectId === null ? (
        <EmptyState title="Select a project" hint="Scene plans are stored per script." />
      ) : (scriptsQuery.data?.length ?? 0) === 0 ? (
        <EmptyState title="No scripts yet" hint="Generate a script first in the Script Editor." />
      ) : (
        <div className="space-y-4">
          <Card>
            <CardContent className="flex flex-wrap items-end gap-4 py-4">
              <Field label="Script">
                <Select value={scriptId ?? ""} onChange={(e) => setScriptId(Number(e.target.value))} className="w-72">
                  {scriptsQuery.data?.map((script) => (
                    <option key={script.id} value={script.id}>
                      #{script.id} · {script.title || "untitled"}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={`Target scenes: ${targetScenes}`}>
                <input
                  type="range"
                  min={3}
                  max={20}
                  value={targetScenes}
                  onChange={(e) => setTargetScenes(Number(e.target.value))}
                  className="w-48 accent-ember-500"
                />
              </Field>
              <Button onClick={() => generate.mutate()} disabled={generate.isPending || scriptId === null}>
                {generate.isPending ? <Spinner /> : <Wand2 className="h-4 w-4" />} Break into scenes
              </Button>
              {scenesQuery.data && scenesQuery.data.length > 0 && (
                <div className="ml-auto text-right text-xs text-studio-400">
                  <div className="text-base font-bold tabular-nums text-studio-100">{scenesQuery.data.length} scenes</div>
                  <div>~{formatDuration(total)} total narration</div>
                </div>
              )}
            </CardContent>
          </Card>

          {scenesQuery.data && scenesQuery.data.length > 0 ? (
            <div className="grid gap-3 md:grid-cols-2">
              {scenesQuery.data.map((scene) => (
                <Card key={scene.id} className="transition hover:border-studio-600">
                  <CardHeader className="flex-row items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-studio-800 text-sm font-bold text-ember-400">
                        {scene.index + 1}
                      </div>
                      <div className="min-w-0">
                        <CardTitle className="line-clamp-2 text-sm leading-snug">{scene.title}</CardTitle>
                        <CardDescription className="mt-1 text-[11px]">{scene.description}</CardDescription>
                      </div>
                    </div>
                    <Badge tone="ember">{formatDuration(scene.duration_seconds)}</Badge>
                  </CardHeader>
                  <CardContent className="space-y-2">
                    <p className="line-clamp-3 text-xs leading-relaxed text-studio-300">{scene.narration}</p>
                    <div className="flex items-center gap-2 text-[10px] uppercase tracking-wider text-studio-500">
                      <ImageIcon className="h-3 w-3" /> {scene.visual_notes || "visual TBD"}
                      <Clapperboard className="ml-2 h-3 w-3" /> {scene.status}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No scene plan yet"
              hint="Click “Break into scenes” — the planner splits the script on paragraph boundaries and estimates runtime at 180 wpm."
              action={<Layers className="h-6 w-6 text-studio-600" />}
            />
          )}
        </div>
      )}
    </div>
  );
}
