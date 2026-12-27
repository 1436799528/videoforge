import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, FlaskConical, Plus, Search, ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { ProjectPicker, useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/forms";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";
import { Table, Td, Th } from "@/components/ui/table";
import { formatRelative } from "@/lib/utils";

interface InlineSource {
  title: string;
  content: string;
}

export function ResearchCentrePage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const { projectId } = useActiveProject();

  const [topic, setTopic] = useState("");
  const [urls, setUrls] = useState("");
  const [notes, setNotes] = useState("");

  const sourcesQuery = useQuery({
    queryKey: ["research", projectId],
    queryFn: () => api.listResearch(projectId as number),
    enabled: projectId !== null,
  });
  const trendsQuery = useQuery({
    queryKey: ["trends", projectId],
    queryFn: () => api.listTrends(projectId as number),
    enabled: projectId !== null,
  });

  const runResearch = useMutation({
    mutationFn: () => {
      const parsedUrls = urls
        .split(/\s+/)
        .map((u) => u.trim())
        .filter((u) => u.length > 0);
      const sources: InlineSource[] = notes.trim()
        ? [{ title: "Pasted notes", content: notes.trim() }]
        : [];
      return api.runResearch(projectId as number, {
        topic: topic.trim() || "research",
        urls: parsedUrls,
        sources,
      });
    },
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["research", projectId] });
      const saved = (result as { sources_saved?: number }).sources_saved ?? 0;
      toast(`Research saved ${saved} source${saved === 1 ? "" : "s"}.`, "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Research failed.", "error"),
  });

  return (
    <div>
      <PageHeader
        title="Research Centre"
        description="Harvest original research: URLs you control, pasted notes, and CC-licensed reference media. Every source keeps its licence."
        action={<ProjectPicker />}
      />

      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><FlaskConical className="h-4 w-4 text-ember-400" /> Run Research</CardTitle>
            <CardDescription>SSRF-guarded fetcher — private/reserved addresses are refused.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <Field label="Topic">
              <Input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="tidal energy in Europe" />
            </Field>
            <Field label="Source URLs" hint="One per line. Public http(s) pages only; responses are capped at 5 MB.">
              <Textarea
                value={urls}
                onChange={(e) => setUrls(e.target.value)}
                placeholder={"https://example.org/guide\nhttps://example.com/report"}
                className="min-h-[88px] font-mono text-xs"
              />
            </Field>
            <Field label="Pasted research notes">
              <Textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Facts worth keeping, in your own words…"
                className="min-h-[88px]"
              />
            </Field>
            <Button
              className="w-full"
              disabled={projectId === null || runResearch.isPending || (!topic.trim() && !urls.trim() && !notes.trim())}
              onClick={() => runResearch.mutate()}
            >
              {runResearch.isPending ? <Spinner /> : <Search className="h-4 w-4" />}
              Gather sources
            </Button>
            <p className="flex items-start gap-2 rounded-lg border border-studio-800 bg-studio-850/50 p-3 text-[11px] leading-snug text-studio-500">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" />
              Copyright safeguards: sources are stored with licence metadata; the script agent
              writes original narration and never quotes external text verbatim.
            </p>
          </CardContent>
        </Card>

        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle>Sources ({sourcesQuery.data?.length ?? 0})</CardTitle>
            <CardDescription>Recorded in the <code>research_sources</code> table.</CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            {projectId === null ? (
              <EmptyState title="Select a project above" hint="Research is scoped per project." />
            ) : sourcesQuery.data && sourcesQuery.data.length > 0 ? (
              <Table>
                <thead>
                  <tr><Th>Source</Th><Th>Type</Th><Th>Licence</Th><Th>Retrieved</Th></tr>
                </thead>
                <tbody>
                  {sourcesQuery.data.map((source) => (
                    <tr key={source.id}>
                      <Td>
                        <div className="max-w-[280px]">
                          <div className="truncate text-xs font-medium text-studio-100">{source.title || "untitled"}</div>
                          {source.url && (
                            <a
                              href={source.url}
                              target="_blank"
                              rel="noreferrer"
                              className="mt-0.5 flex items-center gap-1 truncate text-[11px] text-sky-400 hover:underline"
                            >
                              {source.url.slice(0, 64)} <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                        </div>
                      </Td>
                      <Td><Badge tone="info">{source.source_type}</Badge></Td>
                      <Td className="text-xs text-studio-300">{source.licence}</Td>
                      <Td className="text-xs text-studio-500">{formatRelative(source.retrieved_at)}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <EmptyState title="No sources yet" hint="Run the research step or paste notes on the left." />
            )}
          </CardContent>
        </Card>
      </div>

      {/* Trends */}
      <Card className="mt-4">
        <CardHeader>
          <CardTitle>Trend Signals</CardTitle>
          <CardDescription>Deterministic local scoring — keyword frequency and research volume mapped to a 0–100 signal.</CardDescription>
        </CardHeader>
        <CardContent>
          {trendsQuery.data && trendsQuery.data.length > 0 ? (
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
              {trendsQuery.data.slice(0, 8).map((trend) => (
                <div key={trend.id} className="rounded-lg border border-studio-800 bg-studio-850/60 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold text-studio-200">{trend.topic}</span>
                    <span className="text-lg font-bold tabular-nums text-ember-400">{trend.score.toFixed(0)}</span>
                  </div>
                  <div className="mt-0.5 text-[10px] uppercase tracking-wider text-studio-500">{trend.platform} · {trend.signal}</div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState title="No trend signals yet" hint="Trends are recorded when research or the full pipeline runs." />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
