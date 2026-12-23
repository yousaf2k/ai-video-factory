/**
 * MasterScriptEditor — story stage 1 + 2 on the project page.
 *
 * Shows the project's master script with Save / Regenerate / Generate scenes
 * actions. When the script is edited (or regenerated) after scenes exist, the
 * scenes are flagged out of date until they are regenerated from the new
 * script — the badge and its button live here.
 */
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, FileText, RefreshCw, Save, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api, getApiErrorMessage } from "@/services/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { Project } from "@/types";

interface MasterScriptEditorProps {
  project: Project;
}

export function MasterScriptEditor({ project }: MasterScriptEditorProps) {
  const projectId = project.project_id;
  const queryClient = useQueryClient();

  const savedScript = project.story?.master_script || "";
  const hasScenes = (project.story?.scenes?.length || 0) > 0;
  const scenesStale = !!project.scenes_stale;

  const [draft, setDraft] = useState(savedScript);
  const [isSaving, setIsSaving] = useState(false);
  const [isRegenerating, setIsRegenerating] = useState(false);
  const [isGeneratingScenes, setIsGeneratingScenes] = useState(false);

  // Follow the saved script when the project refreshes (regeneration, agent
  // edits) unless the user has unsaved changes of their own.
  const [dirty, setDirty] = useState(false);
  useEffect(() => {
    if (!dirty) setDraft(savedScript);
  }, [savedScript, dirty]);

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    queryClient.invalidateQueries({ queryKey: ["projects"] });
  };

  const handleSave = async () => {
    try {
      setIsSaving(true);
      await api.updateMasterScript(projectId, draft);
      setDirty(false);
      refresh();
      toast.success(
        hasScenes
          ? "Master script saved — regenerate the scenes to apply it."
          : "Master script saved."
      );
    } catch (error) {
      console.error("Failed to save master script:", error);
      toast.error(getApiErrorMessage(error, "Failed to save master script."));
    } finally {
      setIsSaving(false);
    }
  };

  const handleRegenerate = async () => {
    if (hasScenes &&
        !confirm("Regenerating replaces the master script. The current scenes will be marked out of date — regenerate them afterwards. Continue?")) {
      return;
    }
    try {
      setIsRegenerating(true);
      await api.generateMasterScript(projectId);
      setDirty(false);
      refresh();
      toast.success("Master script regenerated.");
    } catch (error) {
      console.error("Failed to regenerate master script:", error);
      toast.error(getApiErrorMessage(error, "Failed to regenerate master script."));
    } finally {
      setIsRegenerating(false);
    }
  };

  const handleGenerateScenes = async () => {
    try {
      setIsGeneratingScenes(true);
      await api.generateScenes(projectId);
      refresh();
      toast.success("Scenes generated from the master script.");
    } catch (error) {
      console.error("Failed to generate scenes:", error);
      toast.error(getApiErrorMessage(error, "Failed to generate scenes."));
    } finally {
      setIsGeneratingScenes(false);
    }
  };

  const busy = isSaving || isRegenerating || isGeneratingScenes;

  return (
    <div className="mb-8 rounded-xl border border-border/50 bg-card/50 p-4 space-y-3 backdrop-blur-md">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <FileText className="w-4 h-4 shrink-0 text-primary" />
          <p className="text-sm font-semibold">
            Master Script
            {project.master_script_director && (
              <span className="ml-2 text-xs font-normal text-muted-foreground">
                {project.master_script_director}
              </span>
            )}
          </p>
          {scenesStale && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-500 border border-amber-500/20">
              <AlertTriangle className="w-3 h-3" />
              Scenes out of date
            </span>
          )}
        </div>
        <div className="flex flex-wrap gap-2 shrink-0">
          <Button
            variant="outline"
            size="sm"
            onClick={handleRegenerate}
            disabled={busy}
          >
            <RefreshCw className={`w-3.5 h-3.5 mr-1.5 ${isRegenerating ? "animate-spin" : ""}`} />
            {isRegenerating ? "Regenerating..." : "Regenerate script"}
          </Button>
          <Button
            size="sm"
            onClick={handleSave}
            disabled={busy || !dirty || !draft.trim()}
          >
            <Save className="w-3.5 h-3.5 mr-1.5" />
            {isSaving ? "Saving..." : "Save"}
          </Button>
          <Button
            size="sm"
            onClick={handleGenerateScenes}
            disabled={busy || !draft.trim()}
          >
            <Sparkles className={`w-3.5 h-3.5 mr-1.5 ${isGeneratingScenes ? "animate-spin" : ""}`} />
            {isGeneratingScenes
              ? "Generating scenes..."
              : scenesStale
                ? "Regenerate scenes"
                : hasScenes
                  ? "Regenerate scenes"
                  : "Generate scenes"}
          </Button>
        </div>
      </div>

      <Textarea
        value={draft}
        onChange={(e) => {
          setDraft(e.target.value);
          setDirty(true);
        }}
        className="min-h-[220px] resize-y bg-background font-mono text-sm leading-relaxed"
        placeholder="The master script — the story the scenes are built from."
      />

      {scenesStale && (
        <p className="text-xs text-amber-500">
          The master script changed since the scenes were made. Saving edits here
          does not touch them — use &quot;Regenerate scenes&quot; to rebuild the
          scenes (and title, style and cast) from this script.
        </p>
      )}
    </div>
  );
}