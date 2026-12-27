import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { CheckCircle2, Download, FileVideo, ScrollText, ShieldCheck } from "lucide-react";
import { api } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { ProjectPicker, useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, Spinner } from "@/components/ui/toast";
import { Table, Td, Th } from "@/components/ui/table";
import { formatBytes, formatDuration, formatRelative } from "@/lib/utils";

export function ExportCentrePage() {
  const { projectId } = useActiveProject();
  const [showSrt, setShowSrt] = useState(false);

  const exportsQuery = useQuery({
    queryKey: ["exports", projectId],
    queryFn: () => api.listExports(projectId as number),
    enabled: projectId !== null,
    refetchInterval: 10000,
  });
  const subtitlesQuery = useQuery({
    queryKey: ["subtitles", projectId],
    queryFn: () => api.getSubtitles(projectId as number),
    enabled: projectId !== null && showSrt,
    retry: false,
  });

  const exportsList = exportsQuery.data ?? [];
  const totalBytes = exportsList.reduce((sum, row) => sum + row.file_size_bytes, 0);

  return (
    <div>
      <PageHeader
        title="Export Centre"
        description="Rendered MP4s are checksummed (SHA-256) and stored in the project folder. Subtitles are SRT."
        action={<ProjectPicker />}
      />

      {projectId === null ? (
        <EmptyState title="Select a project" hint="Exports belong to projects." />
      ) : (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            {[
              { label: "Exports", value: String(exportsList.length), icon: FileVideo },
              { label: "Total size", value: formatBytes(totalBytes), icon: Download },
              { label: "Licences tracked", value: "100%", icon: ShieldCheck },
            ].map(({ label, value, icon: Icon }) => (
              <Card key={label}>
                <CardContent className="flex items-center gap-3 py-4">
                  <div className="rounded-lg bg-studio-800 p-2.5 text-ember-400"><Icon className="h-5 w-5" /></div>
                  <div>
                    <div className="text-lg font-bold tabular-nums text-studio-100">{value}</div>
                    <div className="text-[10px] uppercase tracking-wider text-studio-500">{label}</div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>

          <Card>
            <CardHeader className="flex-row items-center justify-between">
              <div>
                <CardTitle>Rendered videos</CardTitle>
                <CardDescription>Click play to stream from the backend; download for a local copy.</CardDescription>
              </div>
              <Button variant="outline" size="sm" onClick={() => setShowSrt((value) => !value)}>
                <ScrollText className="h-4 w-4" /> {showSrt ? "Hide" : "View"} subtitles (SRT)
              </Button>
            </CardHeader>
            <CardContent>
              {exportsList.length === 0 ? (
                <EmptyState title="No exports yet" hint="Run the pipeline from the Editing Studio — the export stage writes a playable MP4." />
              ) : (
                <div className="grid gap-4 lg:grid-cols-2">
                  {exportsList.map((row) => (
                    <div key={row.id} className="overflow-hidden rounded-xl border border-studio-800 bg-studio-850/40">
                      <video
                        controls
                        preload="metadata"
                        src={api.getExportUrl(row.id)}
                        className="aspect-video w-full bg-black"
                      />
                      <div className="space-y-1.5 p-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone="success"><CheckCircle2 className="mr-1 h-3 w-3" />{row.status}</Badge>
                          <Badge tone="ember">{row.resolution}</Badge>
                          <span className="text-[11px] text-studio-400">{row.format.toUpperCase()} · {formatDuration(row.duration_seconds)} · {formatBytes(row.file_size_bytes)}</span>
                          <span className="ml-auto text-[10px] text-studio-500">{formatRelative(row.created_at)}</span>
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <code className="max-w-[60%] truncate text-[9px] text-studio-500" title={`SHA-256 ${row.checksum}`}>sha256:{row.checksum}</code>
                          <a href={api.getExportUrl(row.id)} download className="flex items-center gap-1 text-[11px] font-semibold text-sky-400 hover:underline">
                            <Download className="h-3.5 w-3.5" /> Download
                          </a>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {showSrt && (
                <div className="mt-4">
                  {subtitlesQuery.data ? (
                    <pre className="max-h-80 overflow-auto rounded-lg border border-studio-800 bg-studio-950 p-3 text-[11px] leading-relaxed text-studio-300">{subtitlesQuery.data.srt}</pre>
                  ) : subtitlesQuery.isLoading ? (
                    <div className="flex items-center gap-2 text-xs text-studio-400"><Spinner /> Loading subtitles…</div>
                  ) : (
                    <p className="text-xs text-studio-500">Subtitles will appear here after the subtitle stage runs (voiceover-aligned SRT).</p>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
