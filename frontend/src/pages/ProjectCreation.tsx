import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Rocket, Sparkles } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/forms";
import { useToast, Spinner } from "@/components/ui/toast";

export function ProjectCreationPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const { setProjectId } = useActiveProject();

  const [name, setName] = useState("");
  const [topic, setTopic] = useState("");
  const [description, setDescription] = useState("");
  const [videoType, setVideoType] = useState<"long_form" | "short_form">("long_form");
  const [resolution, setResolution] = useState<"720p" | "480p">("720p");
  const [alsoRunPipeline, setAlsoRunPipeline] = useState(true);
  const [sourceText, setSourceText] = useState("");
  const [wordCount, setWordCount] = useState(700);

  const create = useMutation({
    mutationFn: async () => {
      const project = await api.createProject({
        name: name.trim(),
        topic: topic.trim(),
        description: description.trim(),
        video_type: videoType,
        target_resolution: resolution,
      });
      if (alsoRunPipeline && topic.trim()) {
        const pipeline = await api.runPipeline({
          project_id: project.id,
          inputs: {
            topic: topic.trim(),
            word_count: wordCount,
            sources: sourceText.trim()
              ? [{ title: "Pasted research", content: sourceText.trim(), licence: "provided-by-user" }]
              : [],
            resolution,
          },
        });
        return { project, jobId: pipeline.job_id, pipelineStatus: pipeline.status };
      }
      return { project, jobId: null as number | null, pipelineStatus: null };
    },
    onSuccess: ({ project, jobId, pipelineStatus }) => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setProjectId(project.id);
      toast(
        jobId
          ? `Project #${project.id} created — pipeline job #${jobId} ${pipelineStatus === "queued" ? "queued" : "started"}.`
          : `Project #${project.id} created.`,
        "success",
      );
      navigate(jobId ? "/edit" : `/scripts`);
    },
    onError: (error) => {
      toast(error instanceof ApiError ? error.message : "Could not create the project.", "error");
    },
  });

  const canSubmit = name.trim().length > 0 && !create.isPending;

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Project Creation"
        description="Define the production, optionally with pasted research notes. The autonomous pipeline can start immediately."
      />

      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle>Production Brief</CardTitle>
            <CardDescription>Saved to the SQLite database — nothing lives in the browser.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <Field label="Project name">
              <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="The Volcano Files" autoFocus />
            </Field>
            <Field label="Topic / working title" hint="Used to steer research, the script and the scene planner.">
              <Input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="the science of volcanoes" />
            </Field>
            <Field label="Description">
              <Textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Angle, audience, constraints…" />
            </Field>
            <div className="grid grid-cols-2 gap-4">
              <Field label="Format">
                <Select value={videoType} onChange={(e) => setVideoType(e.target.value as "long_form" | "short_form")}>
                  <option value="long_form">Long-form YouTube</option>
                  <option value="short_form">Short-form vertical</option>
                </Select>
              </Field>
              <Field label="Target resolution">
                <Select value={resolution} onChange={(e) => setResolution(e.target.value as "720p" | "480p")}>
                  <option value="720p">720p (default)</option>
                  <option value="480p">480p (low resource)</option>
                </Select>
              </Field>
            </div>
            <Field label="Pasted research (optional)" hint="Facts are summarised; nothing external is quoted verbatim in the generated script.">
              <Textarea
                value={sourceText}
                onChange={(e) => setSourceText(e.target.value)}
                placeholder="Paste notes from books, papers or your own reporting…"
                className="min-h-[120px]"
              />
            </Field>
            {alsoRunPipeline && (
              <Field label={`Script length: ${wordCount} words (~${Math.round(wordCount / 180)} min narration)`}>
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
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-ember-400" /> Autopilot</CardTitle>
            <CardDescription>What the autonomous workflow will do after creation.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-sm text-studio-300">
            {[
              "Research agent summarises pasted notes (or your topic)",
              "YouTube discovery via official Data API (needs your key)",
              "Trend analysis scores the topic from local signals",
              "Scriptwriting agent drafts an original narration",
              "Scene planner breaks it into timed scenes",
              "Media acquisition registers your assets + CC Commons media",
              "Voice agent narrates locally (Piper, or labelled fallback)",
              "Subtitle agent writes SRT/VTT cues",
              "Editing agent renders a 720p H.264/AAC MP4",
              "QA agent verifies streams, duration and resolution",
            ].map((step, i) => (
              <div key={i} className="flex items-start gap-2 rounded-lg border border-studio-800/70 bg-studio-850/50 px-3 py-2">
                <span className="mt-0.5 text-[10px] font-bold text-ember-500">{String(i + 1).padStart(2, "0")}</span>
                <span className="text-xs leading-snug">{step}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-studio-800 bg-studio-900/60 p-4">
        <label className="flex cursor-pointer items-center gap-2 text-sm text-studio-200">
          <input
            type="checkbox"
            checked={alsoRunPipeline}
            onChange={(e) => setAlsoRunPipeline(e.target.checked)}
            className="h-4 w-4 accent-ember-500"
          />
          Start the autonomous pipeline immediately after creation
        </label>
        <Button size="lg" disabled={!canSubmit} onClick={() => create.mutate()}>
          {create.isPending ? (
            <>
              <Spinner /> Producing…
            </>
          ) : (
            <>
              <Rocket className="h-4 w-4" /> Create production
            </>
          )}
        </Button>
      </div>
    </div>
  );
}
