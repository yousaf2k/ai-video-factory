/**
 * ComfyUI Servers — the pool of ComfyUI instances the generation queue routes to.
 *
 * Shown on the Configuration page. Every change saves immediately (servers
 * have their own API, separate from the page's single Save button) and applies
 * live: the queue picks up new / re-enabled servers and concurrency changes on
 * its next pass. Lists each server with its live health (online, GPU, queue
 * depth), an enable switch, the asset types it generates, and test / edit /
 * delete. Items are routed to the least busy enabled server allowed to generate
 * their kind of asset, so several servers render in parallel.
 */
"use client";

import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Activity, AlertTriangle, Loader2, Pencil, Plus, RefreshCw, Server, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { api, getApiErrorMessage } from "@/services/api";
import {
  useAddComfyUIServer,
  useComfyUIServers,
  useComfyUIServersStatus,
  useDeleteComfyUIServer,
  useUpdateComfyUIServer,
} from "@/hooks/useComfyUIServers";
import type {
  ComfyUIAssetType,
  ComfyUIAssetTypeInfo,
  ComfyUIServer,
  ComfyUIServerFields,
  ComfyUIServerProbe,
  ComfyUIServerStatus,
} from "@/types";

// Used until the backend's catalog arrives (same order and wording)
const FALLBACK_ASSET_TYPES: ComfyUIAssetTypeInfo[] = [
  { value: "all", label: "All", description: "Generate everything on this server" },
  { value: "image", label: "Images", description: "Shot images, character / prop reference sheets, thumbnails, asset images" },
  { value: "video", label: "Video", description: "Shot videos (i2v / r2v / FLFI2V) and asset videos" },
  { value: "audio", label: "Audio", description: "Sound FX and ComfyUI TTS narration" },
  { value: "background", label: "Backgrounds", description: "Scene background sheets" },
  { value: "music", label: "Music", description: "Scene and shot music" },
];

const NEW_SERVER_URL = "http://127.0.0.1:8188";

function formatBytes(bytes: number | null | undefined): string {
  if (!bytes) return "";
  const gb = bytes / 1024 ** 3;
  return gb >= 1 ? `${gb.toFixed(1)} GB` : `${(bytes / 1024 ** 2).toFixed(0)} MB`;
}

/** "cuda:0 NVIDIA GeForce RTX 5070 Ti : cudaMallocAsync" -> "NVIDIA GeForce RTX 5070 Ti" */
function gpuLabel(name: string | null): string {
  return (name || "GPU").replace(/^\w+:\d+\s*/, "").split(/\s+:\s*/)[0].trim();
}

/** Toggle one asset type in a selection; an empty selection means "all" */
function toggleAssetType(current: ComfyUIAssetType[], type: ComfyUIAssetType): ComfyUIAssetType[] {
  if (type === "all") return current.includes("all") ? [] : ["all"];
  const next = current.filter((t) => t !== "all" && t !== type);
  if (!current.includes(type)) next.push(type);
  return next.length ? next : ["all"];
}

interface ProbeLineProps {
  probe?: ComfyUIServerProbe;
  checking: boolean;
}

function ProbeLine({ probe, checking }: ProbeLineProps) {
  if (checking) {
    return (
      <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <Loader2 className="h-3 w-3 animate-spin" /> Checking…
      </span>
    );
  }
  if (!probe) return null;
  if (!probe.online) {
    return (
      <span className="flex items-start gap-1.5 text-[11px] text-red-500">
        <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
        <span className="break-all">{probe.error || "Unreachable"}</span>
      </span>
    );
  }
  const gpu = probe.gpus?.[0];
  const parts = [
    gpu
      ? `${gpuLabel(gpu.name)}${
          gpu.vram_total ? ` · ${formatBytes(gpu.vram_free)} / ${formatBytes(gpu.vram_total)} VRAM free` : ""
        }`
      : null,
    `queue: ${probe.queue_running} running, ${probe.queue_pending} pending`,
    probe.comfyui_version ? `ComfyUI ${probe.comfyui_version}` : null,
  ].filter(Boolean);
  return <span className="text-[11px] text-muted-foreground">{parts.join(" · ")}</span>;
}

interface ServerDialogProps {
  /** undefined = add a new server */
  server?: ComfyUIServer;
  assetCatalog: ComfyUIAssetTypeInfo[];
  saving: boolean;
  onClose: () => void;
  onSave: (fields: ComfyUIServerFields) => void;
}

/** Add / edit form. Mounted fresh for each server (keyed by the caller), so the
 * draft is initialized once and background refetches never reset a typed form. */
function ServerDialog({ server, assetCatalog, saving, onClose, onSave }: ServerDialogProps) {
  const [draft, setDraft] = useState<Required<ComfyUIServerFields>>({
    name: server?.name ?? "",
    url: server?.url ?? NEW_SERVER_URL,
    output_dir: server?.output_dir ?? "",
    input_dir: server?.input_dir ?? "",
    enabled: server?.enabled ?? true,
    max_concurrent: server?.max_concurrent ?? 1,
    asset_types: server?.asset_types?.length ? server?.asset_types : ["all"],
  });
  const [probe, setProbe] = useState<{ checking: boolean; result?: ComfyUIServerProbe }>({ checking: false });

  const set = <K extends keyof ComfyUIServerFields>(key: K, value: ComfyUIServerFields[K]) =>
    setDraft((prev) => ({ ...prev, [key]: value }));

  const concurrency = Number(draft.max_concurrent) || 0;
  const assetTypes = draft.asset_types ?? [];
  const canSave = draft.url.trim().length > 0 && concurrency >= 1 && assetTypes.length > 0;

  const runTest = async () => {
    setProbe({ checking: true });
    try {
      const result = await api.testComfyUIServer({ url: draft.url.trim() });
      setProbe({ checking: false, result });
    } catch (err) {
      setProbe({ checking: false, result: { online: false, error: getApiErrorMessage(err, "Test failed"), comfyui_version: null, gpus: [], queue_running: 0, queue_pending: 0 } });
    }
  };

  // Enter inside a text field saves (the dialog is not its own <form>, since
  // it renders inside the Configuration page's form)
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && (e.target as HTMLElement).tagName === "INPUT" && canSave && !saving) {
      e.preventDefault();
      onSave(draft);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-w-xl max-h-[90vh] overflow-y-auto" onKeyDown={onKeyDown}>
        <DialogHeader>
          <DialogTitle>{server ? `Edit ${server.name}` : "Add ComfyUI Server"}</DialogTitle>
          <DialogDescription>
            {server?.is_default
              ? "The default server is the .env setup: its URL, directories and concurrency are saved to .env. It cannot be deleted — disable it instead."
              : "Changes apply immediately; the queue starts using the server on its next pass."}
          </DialogDescription>
        </DialogHeader>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <Label htmlFor="comfy-name">Name</Label>
            <Input
              id="comfy-name"
              value={draft.name}
              onChange={(e) => set("name", e.target.value)}
              placeholder="My RTX 5070 Ti"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="comfy-url">ComfyUI URL</Label>
            <Input
              id="comfy-url"
              value={draft.url}
              onChange={(e) => set("url", e.target.value)}
              placeholder={NEW_SERVER_URL}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="comfy-concurrency">Concurrent requests</Label>
            <Input
              id="comfy-concurrency"
              type="number"
              min={1}
              value={draft.max_concurrent}
              onChange={(e) => set("max_concurrent", Number(e.target.value))}
            />
            <p className="text-[10px] text-muted-foreground">
              Prompts this server runs at once. 1 is safest for one GPU — anything more just queues inside ComfyUI.
            </p>
          </div>
          <div className="flex items-center gap-3 pt-6">
            <Switch id="comfy-enabled" checked={draft.enabled} onCheckedChange={(v) => set("enabled", v)} />
            <Label htmlFor="comfy-enabled" className="cursor-pointer">
              Enabled
            </Label>
          </div>
        </div>

        <div className="space-y-2">
          <Label>Generate for</Label>
          <p className="text-[10px] text-muted-foreground">
            Queue items of these kinds may be routed to this server. Unticked kinds never run here.
          </p>
          {assetTypes.length === 0 && (
            <p className="text-[11px] text-amber-600 dark:text-amber-400">Select at least one kind of generation.</p>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2">
            {assetCatalog.map((type) => {
              const checked =
                type.value === "all"
                  ? draft.asset_types?.includes("all") ?? false
                  : !draft.asset_types?.includes("all") && (draft.asset_types?.includes(type.value) ?? false);
              return (
                <div key={type.value} className="flex items-start gap-2">
                  <Checkbox
                    id={`comfy-type-${type.value}`}
                    className="mt-0.5"
                    checked={checked}
                    onCheckedChange={() => set("asset_types", toggleAssetType(assetTypes, type.value))}
                  />
                  <div className="grid gap-0.5">
                    <Label htmlFor={`comfy-type-${type.value}`} className="cursor-pointer text-sm font-normal">
                      {type.label}
                    </Label>
                    <span className="text-[10px] text-muted-foreground">{type.description}</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="space-y-2 border-t border-border/30 pt-4">
          <Label>Directories (optional)</Label>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <Label htmlFor="comfy-output">Output directory</Label>
              <Input
                id="comfy-output"
                value={draft.output_dir}
                onChange={(e) => set("output_dir", e.target.value)}
                placeholder="E:/ComfyUI/Output"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="comfy-input">Input directory</Label>
              <Input
                id="comfy-input"
                value={draft.input_dir}
                onChange={(e) => set("input_dir", e.target.value)}
                placeholder="E:/ComfyUI/input"
              />
            </div>
          </div>
          <p className="text-[10px] text-muted-foreground">
            Leave empty to auto-detect. For a server on another computer leave both empty — files are then
            transferred over HTTP instead of copied.
          </p>
        </div>

        <div className="space-y-1.5">
          <Button type="button" variant="outline" size="sm" onClick={runTest} disabled={probe.checking || !draft.url.trim()}>
            {probe.checking ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <Activity className="h-3.5 w-3.5 mr-1.5" />}
            Test Connection
          </Button>
          <ProbeLine probe={probe.result} checking={probe.checking} />
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="button" onClick={() => onSave(draft)} disabled={!canSave || saving}>
            {saving ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
            {server ? "Save" : "Add Server"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

interface ServerRowProps {
  server: ComfyUIServer;
  /** Live probe result; undefined while unknown (not fetched yet or the status request failed) */
  status?: ComfyUIServerStatus;
  /** The status request failed — show "unknown" rather than a perpetual "Checking" */
  statusFailed: boolean;
  assetCatalog: ComfyUIAssetTypeInfo[];
  busy: boolean;
  onToggle: (enabled: boolean) => void;
  onEdit: () => void;
  onDelete: () => void;
}

function ServerRow({ server, status, statusFailed, assetCatalog, busy, onToggle, onEdit, onDelete }: ServerRowProps) {
  const online = status?.online;
  const labels = useMemo(() => new Map(assetCatalog.map((t) => [t.value, t.label])), [assetCatalog]);
  const inUse = status?.active ?? 0;

  const healthLabel = online === undefined ? (statusFailed ? "Status unavailable" : "Checking") : online ? "Online" : "Offline";

  return (
    <div className="rounded-lg border border-border/60 bg-card/40 p-3">
      <div className="flex items-start gap-3">
        <span
          className={`mt-1 h-2.5 w-2.5 rounded-full shrink-0 ${
            online === undefined ? "bg-muted-foreground/40" : online ? "bg-green-500" : "bg-red-500"
          }`}
          aria-hidden
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-sm">{server.name}</span>
            {server.is_default && server.name !== "Default" && (
              <span
                className="rounded border border-border/60 px-1.5 py-0.5 text-[10px] text-muted-foreground"
                title="The default server comes from .env (COMFY_URL) and cannot be deleted"
              >
                Default
              </span>
            )}
            <span
              className={`text-[10px] uppercase tracking-wide ${
                online === undefined
                  ? "text-muted-foreground"
                  : online
                    ? "text-green-600 dark:text-green-400"
                    : "text-red-500"
              }`}
            >
              {healthLabel}
            </span>
          </div>
          <div className="truncate font-mono text-xs text-muted-foreground">{server.url}</div>
          <div className="mt-1 min-h-4">
            {statusFailed && online === undefined ? (
              <span className="text-[11px] text-muted-foreground">
                Could not reach the status endpoint — is the backend running this version?
              </span>
            ) : (
              <ProbeLine probe={status} checking={false} />
            )}
          </div>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1">
          {server.asset_types.map((type) => (
            <span
              key={type}
              className="rounded-full border border-border/60 bg-muted/40 px-2 py-0.5 text-[10px] text-muted-foreground"
            >
              {labels.get(type) ?? type}
            </span>
          ))}
        </div>
        <span className="text-[11px] text-muted-foreground" title="Prompts this server runs at once">
          {inUse > 0 ? `${inUse} in use · ` : ""}
          {server.max_concurrent} concurrent
        </span>

        <div className="ml-auto flex items-center gap-1.5">
          <Switch
            checked={server.enabled}
            onCheckedChange={onToggle}
            disabled={busy}
            aria-label={`${server.enabled ? "Disable" : "Enable"} ${server.name}`}
          />
          <Button type="button" variant="ghost" size="icon" title="Edit server" onClick={onEdit}>
            <Pencil className="h-4 w-4" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            title={server.is_default ? "The default server cannot be deleted — disable it instead" : "Delete server"}
            onClick={onDelete}
            disabled={server.is_default || busy}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}

export function ComfyUIServersManager() {
  const { data, isLoading, error, refetch } = useComfyUIServers();
  const statusQuery = useComfyUIServersStatus();
  const addMutation = useAddComfyUIServer();
  const updateMutation = useUpdateComfyUIServer();
  const deleteMutation = useDeleteComfyUIServer();

  const [dialog, setDialog] = useState<{ server?: ComfyUIServer } | null>(null);
  // The server to delete stays set while the confirmation fades out, so its
  // name does not flash to a generic title mid-animation
  const [deleteTarget, setDeleteTarget] = useState<ComfyUIServer | null>(null);
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);

  const servers = data?.servers ?? [];
  const assetCatalog = data?.asset_types?.length ? data.asset_types : FALLBACK_ASSET_TYPES;
  const statusById = useMemo(() => new Map((statusQuery.data ?? []).map((s) => [s.id, s])), [statusQuery.data]);

  const onlineCount = servers.filter((s) => statusById.get(s.id)?.online).length;
  const totalSlots = servers.filter((s) => s.enabled).reduce((sum, s) => sum + s.max_concurrent, 0);
  const usedSlots = servers.reduce((sum, s) => sum + (statusById.get(s.id)?.active ?? 0), 0);
  const togglingId = updateMutation.isPending ? updateMutation.variables?.serverId : null;

  const toggle = async (server: ComfyUIServer, enabled: boolean) => {
    try {
      await updateMutation.mutateAsync({ serverId: server.id, fields: { enabled } });
      toast.success(`${server.name} ${enabled ? "enabled" : "disabled"}`);
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Failed to update server"));
    }
  };

  const handleSave = async (fields: ComfyUIServerFields) => {
    const target = dialog?.server;
    try {
      if (target) {
        await updateMutation.mutateAsync({ serverId: target.id, fields });
        toast.success(`Saved ${fields.name || target.name}`);
      } else {
        await addMutation.mutateAsync(fields);
        toast.success("ComfyUI server added");
      }
      setDialog(null);
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Failed to save server"));
    }
  };

  const handleDelete = async () => {
    const target = deleteTarget;
    if (!target) return;
    try {
      await deleteMutation.mutateAsync(target.id);
      toast.success(`Deleted ${target.name}`);
    } catch (err) {
      toast.error(getApiErrorMessage(err, "Failed to delete server"));
    }
    setDeleteConfirmOpen(false);
  };

  if (isLoading) {
    return <p className="text-sm text-muted-foreground">Loading ComfyUI servers…</p>;
  }
  if (error) {
    return (
      <div className="flex items-center gap-3 text-sm text-red-500">
        <AlertTriangle className="h-4 w-4" /> Could not load ComfyUI servers.
        <Button type="button" variant="outline" size="sm" onClick={() => refetch()}>
          Retry
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Server className="h-4 w-4 text-muted-foreground" />
        <span className="text-sm text-muted-foreground">
          {servers.length} server{servers.length === 1 ? "" : "s"} · {onlineCount} online · {usedSlots}/{totalSlots}{" "}
          slot{totalSlots === 1 ? "" : "s"} in use
        </span>
        <div className="ml-auto flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => statusQuery.refetch()}
            disabled={statusQuery.isFetching}
          >
            <RefreshCw className={`h-3.5 w-3.5 mr-1.5 ${statusQuery.isFetching ? "animate-spin" : ""}`} />
            Refresh
          </Button>
          <Button type="button" size="sm" onClick={() => setDialog({})}>
            <Plus className="h-3.5 w-3.5 mr-1.5" />
            Add Server
          </Button>
        </div>
      </div>

      <div className="space-y-2">
        {servers.map((server) => (
          <ServerRow
            key={server.id}
            server={server}
            status={statusById.get(server.id)}
            statusFailed={statusQuery.isError}
            assetCatalog={assetCatalog}
            busy={togglingId === server.id}
            onToggle={(enabled) => toggle(server, enabled)}
            onEdit={() => setDialog({ server })}
            onDelete={() => {
              setDeleteTarget(server);
              setDeleteConfirmOpen(true);
            }}
          />
        ))}
      </div>

      <p className="text-[10px] text-muted-foreground">
        Queue items go to the least busy enabled server allowed to generate their kind of asset, so several servers
        render in parallel. An offline server is skipped until it answers again. Server changes save immediately.
      </p>

      {dialog && (
        <ServerDialog
          key={dialog.server?.id ?? "new"}
          server={dialog.server}
          assetCatalog={assetCatalog}
          saving={addMutation.isPending || updateMutation.isPending}
          onClose={() => setDialog(null)}
          onSave={handleSave}
        />
      )}

      <ConfirmDialog
        open={deleteConfirmOpen}
        onOpenChange={setDeleteConfirmOpen}
        onConfirm={handleDelete}
        type="delete"
        title={`Delete ${deleteTarget?.name ?? "server"}?`}
        description="Queued items that need this server will wait for another one. Items already rendering on it keep running."
        confirmText="Delete"
      />
    </div>
  );
}
