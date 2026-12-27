import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Check, FileText, PenLine, Save, Wand2 } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { ProjectPicker, useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/forms";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";
import { formatDuration } from "@/lib/utils";

export function ScriptEditorPage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const navigate = useNavigate();
  const { projectId } = useActiveProject();

  const scriptsQuery = useQuery({
    queryKey: ["scripts", projectId],
    queryFn: () => api.listScripts(projectId as number),
    enabled: projectId !== null,
  });

  const [scriptId, setScriptId] = useState<number | null>(null);
  const [content, setContent] = useState("");
  const [title, setTitle] = useState("");
  const [tone, setTone] = useState("informative");
  const [wordCount, setWordCount] = useState(700);

  useEffect(() => {
    if (scriptId === null && scriptsQuery.data && scriptsQuery.data.length > 0) {
      setScriptId(scriptsQuery.data[0].id);
    }
  }, [scriptsQuery.data, scriptId]);

  const scriptQuery = useQuery({
    queryKey: ["script", scriptId],
    queryFn: () => api.getScript(scriptId as number),
    enabled: scriptId !== null,
  });

  useEffect(() => {
    if (scriptQuery.data) {
      setContent(scriptQuery.data.content);
      setTitle(scriptQuery.data.title);
    }
  }, [scriptQuery.data]);

  const dirty = scriptQuery.data ? content !== scriptQuery.data.content || title !== scriptQuery.data.title : false;
  const words = useMemo(() => content.trim().split(/\s+/).filter(Boolean).length, [content]);

  const save = useMutation({
    mutationFn: () => api.updateScript(scriptId as number, { content, title }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["script", scriptId] });
      queryClient.invalidateQueries({ queryKey: ["scripts", projectId] });
      toast("Script saved to the database.", "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Save failed.", "error"),
  });

  const generate = useMutation({
    mutationFn: () =>
      api.generateScript(projectId as number, {
        topic: scriptQuery.data?.topic || "explainer",
        tone,
        word_count: wordCount,
      }),
    onSuccess: (result) => {
      const newId = (result as { script_id?: number }).script_id;
      queryClient.invalidateQueries({ queryKey: ["scripts", projectId] });
      if (newId) setScriptId(newId);
      toast("New draft generated.", "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Generation failed.", "error"),
  });

  return (
    <div>
      <PageHeader
        title="Script Editor"
        description="Every save writes through to SQLite; the scene planner reads from it."
        action={<ProjectPicker />}
      />

      {projectId === null ? (
        <EmptyState title="Select a project" hint="Scripts belong to projects. Create one in Project Creation first." />
      ) : scriptsQuery.data && scriptsQuery.data.length === 0 ? (
        <EmptyState
          title="No script yet"
          hint="Generate your first original draft with the autonomous scriptwriter."
          action={
            <Button onClick={() => generate.mutate()} disabled={generate.isPending}>
              {generate.isPending ? <Spinner /> : <Wand2 className="h-4 w-4" />} Generate first draft
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-4">
          {/* Script list + generate panel */}
          <div className="space-y-4">
            <Card>
              <CardHeader>
                <CardTitle className="text-sm">Scripts in project</CardTitle>
              </CardHeader>
              <CardContent className="space-y-1.5 p-2">
                {scriptsQuery.data?.map((script) => (
                  <button
                    key={script.id}
                    onClick={() => setScriptId(script.id)}
                    className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                      script.id === scriptId
                        ? "border-ember-600/60 bg-ember-500/10"
                        : "border-transparent hover:bg-studio-850"
                    }`}
                  >
                    <div className="truncate text-xs font-semibold text-studio-100">{script.title || `Script #${script.id}`}</div>
                    <div className="mt-0.5 flex items-center gap-2 text-[10px] text-studio-500">
                      <span>{script.word_count} words</span>
                      <span>·</span>
                      <span>{script.model_used}</span>
                    </div>
                  </button>
                ))}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-sm"><Wand2 className="h-4 w-4 text-ember-400" /> Generate</CardTitle>
                <CardDescription>Uses local Ollama when available; otherwise a clearly-labelled deterministic fallback.</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <Field label="Tone">
                  <Select value={tone} onChange={(e) => setTone(e.target.value)}>
                    {["informative", "documentary", "casual", "dramatic", "playful", "analytical"].map((t) => (
                      <option key={t} value={t}>{t}</option>
                    ))}
                  </Select>
                </Field>
                <Field label={`Target length: ${wordCount} words`}>
                  <input
                    type="range"
                    min={150}
                    max={2000}
                    step={50}
                    value={wordCount}
                    onChange={(e) => setWordCount(Number(e.target.value))}
                    className="w-full accent-ember-500"
                  />
                </Field>
                <Button className="w-full" variant="outline" onClick={() => generate.mutate()} disabled={generate.isPending}>
                  {generate.isPending ? <Spinner /> : <Wand2 className="h-4 w-4" />} New draft
                </Button>
                <Button className="w-full" variant="ghost" onClick={() => navigate("/scenes")}>
                  Break into scenes →
                </Button>
              </CardContent>
            </Card>
          </div>

          {/* Editor */}
          <Card className="lg:col-span-3">
            <CardHeader className="flex-row items-center justify-between">
              <div className="flex items-center gap-3">
                <PenLine className="h-4 w-4 text-ember-400" />
                {scriptQuery.data && (
                  <Badge tone={scriptQuery.data.model_used.startsWith("ollama") ? "success" : "warning"}>
                    {scriptQuery.data.model_used}
                  </Badge>
                )}
              </div>
              <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending || scriptId === null}>
                {save.isPending ? <Spinner /> : dirty ? <Save className="h-4 w-4" /> : <Check className="h-4 w-4" />}
                {dirty ? "Save script" : "Saved"}
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              <Field label="Title">
                <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Script title" />
              </Field>
              <Textarea
                value={content}
                onChange={(e) => setContent(e.target.value)}
                spellCheck={false}
                className="min-h-[480px] font-mono text-[13px] leading-6"
                placeholder="# Title\n\nCold open…"
              />
              <div className="flex items-center justify-between text-[11px] text-studio-500">
                <span className="flex items-center gap-1.5"><FileText className="h-3.5 w-3.5" /> {words} words · ~{formatDuration((words / 180) * 60)} narration</span>
                <span>{dirty ? "Unsaved changes" : "All changes saved"}</span>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
