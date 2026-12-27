import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AudioLines, ListMusic, Mic2, Play, Volume2 } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { ProjectPicker, useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/forms";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";
import { formatDuration, formatRelative } from "@/lib/utils";

const VOICES = [
  { id: "en_US-lessac-medium", label: "Lessac (US, warm)" },
  { id: "en_US-amy-medium", label: "Amy (US, bright)" },
  { id: "en_GB-alan-medium", label: "Alan (UK, documentary)" },
  { id: "en_US-libritts-high", label: "LibriTTS (US, narrator)" },
];

export function VoiceStudioPage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const { projectId } = useActiveProject();

  const scriptsQuery = useQuery({
    queryKey: ["scripts", projectId],
    queryFn: () => api.listScripts(projectId as number),
    enabled: projectId !== null,
  });
  const voiceoversQuery = useQuery({
    queryKey: ["voiceovers", projectId],
    queryFn: () => api.listVoiceovers(projectId as number),
    enabled: projectId !== null,
    refetchInterval: 5000,
  });

  const [scriptId, setScriptId] = useState<number | "">("");
  const [voice, setVoice] = useState(VOICES[0].id);
  const [customText, setCustomText] = useState("");
  const [mode, setMode] = useState<"script" | "custom">("script");

  const generate = useMutation({
    mutationFn: () =>
      api.generateVoiceover(
        projectId as number,
        mode === "script"
          ? { script_id: scriptId === "" ? undefined : Number(scriptId), voice }
          : { text: customText.trim(), voice },
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["voiceovers", projectId] });
      toast("Voiceover synthesised. It will appear below with duration metadata.", "success");
      if (mode === "custom") setCustomText("");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Voiceover failed.", "error"),
  });

  const voiceovers = voiceoversQuery.data ?? [];
  const usingPiper = voiceovers.some((v) => v.engine === "piper");

  return (
    <div>
      <PageHeader
        title="Voice Studio"
        description="Local neural narration via Piper when installed; otherwise a clearly-labelled offline placeholder tone (not silence)."
        action={<ProjectPicker />}
      />

      {projectId === null ? (
        <EmptyState title="Select a project" hint="Voiceovers are attached to projects and scripts." />
      ) : (
        <div className="grid gap-4 lg:grid-cols-5">
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Mic2 className="h-4 w-4 text-ember-400" /> Synthesize</CardTitle>
              <CardDescription>Narration never leaves the machine — no paid TTS API required.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex gap-1.5 rounded-lg border border-studio-800 bg-studio-850 p-1">
                {(["script", "custom"] as const).map((value) => (
                  <button
                    key={value}
                    onClick={() => setMode(value)}
                    className={`flex-1 rounded-md px-3 py-1.5 text-xs font-semibold capitalize transition ${
                      mode === value ? "bg-ember-500 text-studio-950" : "text-studio-400 hover:text-studio-200"
                    }`}
                  >
                    {value === "script" ? "From script" : "Custom text"}
                  </button>
                ))}
              </div>

              {mode === "script" ? (
                <Field label="Script">
                  <Select value={scriptId} onChange={(e) => setScriptId(e.target.value === "" ? "" : Number(e.target.value))}>
                    <option value="">Latest script</option>
                    {scriptsQuery.data?.map((script) => (
                      <option key={script.id} value={script.id}>
                        #{script.id} · {script.title || "untitled"} ({script.word_count} words)
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : (
                <Field label="Text to narrate">
                  <Textarea
                    value={customText}
                    onChange={(e) => setCustomText(e.target.value)}
                    placeholder="Type a line of narration…"
                    className="min-h-[120px]"
                  />
                </Field>
              )}

              <Field label="Voice">
                <Select value={voice} onChange={(e) => setVoice(e.target.value)}>
                  {VOICES.map((v) => (
                    <option key={v.id} value={v.id}>{v.label}</option>
                  ))}
                </Select>
              </Field>

              <Button
                className="w-full"
                onClick={() => generate.mutate()}
                disabled={generate.isPending || (mode === "custom" && customText.trim().length === 0)}
              >
                {generate.isPending ? <Spinner /> : <Volume2 className="h-4 w-4" />} Synthesize narration
              </Button>
              <p className="text-[11px] leading-snug text-studio-500">
                Engine is recorded per take. If Piper is installed, you get neural speech;
                otherwise the built-in fallback generates placeholder audio and labels itself —
                never silent files.
              </p>
            </CardContent>
          </Card>

          <Card className="lg:col-span-3">
            <CardHeader className="flex-row items-center justify-between">
              <div>
                <CardTitle>Takes ({voiceovers.length})</CardTitle>
                <CardDescription>{usingPiper ? "Piper voice models detected in use." : "No Piper-generated takes yet."}</CardDescription>
              </div>
              <AudioLines className="h-5 w-5 text-studio-600" />
            </CardHeader>
            <CardContent className="space-y-2 p-3">
              {voiceovers.length === 0 ? (
                <EmptyState title="No voiceovers yet" hint="Synthesize from a script or custom text." />
              ) : (
                voiceovers.map((vo) => (
                  <div key={vo.id} className="flex flex-wrap items-center gap-3 rounded-lg border border-studio-800 bg-studio-850/50 p-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-studio-800 text-ember-400">
                      <Play className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 flex-1 basis-48">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-semibold text-studio-100">#{vo.id} · {vo.voice}</span>
                        <Badge tone={vo.engine === "piper" ? "success" : "warning"}>{vo.engine}</Badge>
                      </div>
                      <p className="mt-0.5 line-clamp-1 text-[11px] text-studio-400">{vo.text_preview}</p>
                      <div className="mt-0.5 text-[10px] text-studio-500">
                        {formatDuration(vo.duration_seconds)} · {formatRelative(vo.created_at)} · {vo.status}
                      </div>
                    </div>
                    {/* Preload=metadata avoids fetching the whole file just to show duration */}
                    <audio controls preload="metadata" src={api.getVoiceoverUrl(vo.id)} className="h-8 max-w-[220px]" />
                  </div>
                ))
              )}
              {voiceovers.length > 0 && (
                <div className="flex items-center gap-2 px-1 text-[11px] text-studio-500">
                  <ListMusic className="h-3.5 w-3.5" /> Subtitles for the selected script can be viewed in the Export Centre after a pipeline run.
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
