import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Film, ImageIcon, Music, Upload, FileBadge } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { PageHeader } from "@/components/layout/AppShell";
import { ProjectPicker, useActiveProject } from "@/components/layout/ProjectPicker";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, Spinner, useToast } from "@/components/ui/toast";
import { Table, Td, Th } from "@/components/ui/table";
import { formatBytes, formatDuration, formatRelative } from "@/lib/utils";

function assetIcon(mime: string) {
  if (mime.startsWith("video")) return Film;
  if (mime.startsWith("image")) return ImageIcon;
  if (mime.startsWith("audio")) return Music;
  return FileBadge;
}

function licenceTone(licence: string): "success" | "warning" | "info" {
  const l = licence.toLowerCase();
  if (l.includes("cc") || l.includes("owned") || l.includes("public")) return "success";
  if (l.includes("fair")) return "warning";
  return "info";
}

export function MediaLibraryPage() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const { projectId } = useActiveProject();
  const fileInput = useRef<HTMLInputElement>(null);
  const [filter, setFilter] = useState<"all" | "upload" | "commons">("all");

  const assetsQuery = useQuery({
    queryKey: ["assets", projectId],
    queryFn: () => api.listAssets(projectId as number),
    enabled: projectId !== null,
  });

  const upload = useMutation({
    mutationFn: (file: File) => api.uploadAsset(projectId as number, file),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["assets", projectId] });
      toast(`Uploaded ${result.filename} (${formatBytes(result.file_size_bytes)}).`, "success");
    },
    onError: (error) => toast(error instanceof ApiError ? error.message : "Upload failed.", "error"),
  });

  const assets = (assetsQuery.data ?? []).filter((asset) =>
    filter === "all" ? true : asset.source === filter,
  );

  return (
    <div>
      <PageHeader
        title="Media Library"
        description="Every asset keeps its source and licence. Uploads land in the project's media folder; Commons media stays CC-licensed."
        action={
          <div className="flex items-center gap-2">
            <ProjectPicker />
            <input
              ref={fileInput}
              type="file"
              className="hidden"
              accept=".png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.mov,.mp3,.wav,.ogg,.m4a,.srt,.vtt"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file && projectId !== null) upload.mutate(file);
                event.target.value = "";
              }}
            />
            <Button
              onClick={() => fileInput.current?.click()}
              disabled={projectId === null || upload.isPending}
            >
              {upload.isPending ? <Spinner /> : <Upload className="h-4 w-4" />} Upload
            </Button>
          </div>
        }
      />

      <Card>
        <CardHeader className="flex-row items-center justify-between">
          <div>
            <CardTitle>Assets ({assets.length})</CardTitle>
            <CardDescription>Stored under data/projects/&lt;id&gt;/media — served read-only through /api/assets/:id/file.</CardDescription>
          </div>
          <div className="flex gap-1.5">
            {(["all", "upload", "commons"] as const).map((value) => (
              <button
                key={value}
                onClick={() => setFilter(value)}
                className={`rounded-md px-2.5 py-1.5 text-xs font-medium capitalize transition ${
                  filter === value ? "bg-ember-500/20 text-ember-400" : "text-studio-400 hover:bg-studio-800"
                }`}
              >
                {value}
              </button>
            ))}
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {projectId === null ? (
            <EmptyState title="Select a project" hint="Assets belong to a project." />
          ) : assets.length === 0 ? (
            <EmptyState
              title="No media yet"
              hint="Upload your own files, or run the pipeline — it can fetch CC-licensed stills from Wikimedia Commons."
            />
          ) : (
            <Table>
              <thead>
                <tr><Th>Asset</Th><Th>Source</Th><Th>Licence</Th><Th>Size</Th><Th>Added</Th><Th /></tr>
              </thead>
              <tbody>
                {assets.map((asset) => {
                  const Icon = assetIcon(asset.mime_type || "");
                  return (
                    <tr key={asset.id}>
                      <Td>
                        <div className="flex items-center gap-2">
                          <Icon className="h-4 w-4 shrink-0 text-studio-500" />
                          <div className="min-w-0">
                            <div className="max-w-[240px] truncate text-xs font-medium text-studio-100">{asset.filename}</div>
                            <div className="text-[10px] text-studio-500">
                              {asset.width && asset.height ? `${asset.width}×${asset.height} · ` : ""}
                              {asset.duration_seconds ? formatDuration(asset.duration_seconds) : asset.mime_type}
                            </div>
                          </div>
                        </div>
                      </Td>
                      <Td><Badge tone={asset.source === "commons" ? "info" : "neutral"}>{asset.source}</Badge></Td>
                      <Td><Badge tone={licenceTone(asset.licence)}>{asset.licence}</Badge></Td>
                      <Td className="text-xs text-studio-300">{formatBytes(asset.file_size_bytes)}</Td>
                      <Td className="text-xs text-studio-500">{formatRelative(asset.created_at)}</Td>
                      <Td>
                        <div className="flex items-center gap-2">
                          <a
                            href={api.getAssetFileUrl(asset.id)}
                            target="_blank"
                            rel="noreferrer"
                            className="rounded-md border border-studio-800 p-1.5 text-studio-400 transition hover:border-studio-600 hover:text-studio-200"
                            title="Open file"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                          {asset.source_url && (
                            <a
                              href={asset.source_url}
                              target="_blank"
                              rel="noreferrer"
                              className="rounded-md border border-studio-800 p-1.5 text-studio-400 transition hover:border-studio-600 hover:text-studio-200"
                              title="Source page & licence"
                            >
                              <FileBadge className="h-3.5 w-3.5" />
                            </a>
                          )}
                        </div>
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
