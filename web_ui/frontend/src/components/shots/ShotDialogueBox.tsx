/**
 * ShotDialogueBox - the `<d>` speech blocks of a shot's video prompt, listed
 * as `Character Name : dialog` lines below the prompt. Editing a line and
 * saving rewrites the words inside its `<d>` block (the `[Language]` tag and
 * everything around the block stay as they are); deleting a line removes its
 * block. A line typed fresh has no block to go into and is reported instead.
 */
import { useEffect, useMemo, useState } from "react";
import { Loader2, MessageSquareText, RotateCcw, Save } from "lucide-react";
import { Character, DialogueLine } from "@/types";
import { applyDialogueEdits, formatDialogueLines, parseShotDialogue } from "@/lib/shotDialogue";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

interface ShotDialogueBoxProps {
  /** The video prompt the dialogue is read from and written back into */
  prompt: string;
  /** Persists the rewritten prompt (shot update), including toasts */
  onSave: (videoPrompt: string) => Promise<void>;
  /** Story cast — traces speaker ids back to character names */
  characters?: Character[];
  /** The owning scene's scripted dialogue */
  sceneDialogue?: DialogueLine[];
  /** Character names listed on the shot */
  shotCharacters?: string[];
}

export function ShotDialogueBox({
  prompt,
  onSave,
  characters,
  sceneDialogue,
  shotCharacters,
}: ShotDialogueBoxProps) {
  const [savedPrompt, setSavedPrompt] = useState(prompt);
  // null = untouched, shows the prompt's own lines
  const [draft, setDraft] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const context = useMemo(
    () => ({ cast: characters, scripted: sceneDialogue, shotCharacters }),
    [characters, sceneDialogue, shotCharacters],
  );
  const lines = useMemo(() => parseShotDialogue(savedPrompt, context), [savedPrompt, context]);
  const formatted = useMemo(() => formatDialogueLines(lines), [lines]);

  // A saved prompt (refetched after the mutation) resets the box
  useEffect(() => {
    if (prompt !== savedPrompt) {
      setSavedPrompt(prompt);
      setDraft(null);
    }
  }, [prompt, savedPrompt]);

  const text = draft ?? formatted;
  const dirty = draft !== null && draft !== formatted;
  const preview = useMemo(() => applyDialogueEdits(savedPrompt, lines, text), [savedPrompt, lines, text]);

  const handleSave = async () => {
    setIsSaving(true);
    try {
      await onSave(preview.prompt);
    } finally {
      // The refetched shot resets the box; on failure the edits stay
      setIsSaving(false);
    }
  };

  return (
    <div className="mt-2 rounded border border-border/70 bg-background p-2">
      <div className="flex items-center justify-between mb-1 gap-2">
        <div className="flex items-center gap-1.5 text-xs text-muted-foreground uppercase font-bold tracking-wider min-w-0">
          <MessageSquareText className="w-3.5 h-3.5 shrink-0" />
          <span className="whitespace-nowrap">Dialogue</span>
          <span className="text-[9px] px-1.5 py-0.5 rounded font-semibold bg-violet-500 text-white normal-case tracking-normal">
            {lines.length} line{lines.length === 1 ? "" : "s"}
          </span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {dirty && (
            <Button
              variant="ghost"
              size="icon"
              className="h-6 w-6"
              onClick={() => setDraft(null)}
              title="Revert changes"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            className="h-6 gap-1 px-2 text-xs"
            onClick={handleSave}
            disabled={!dirty || isSaving}
            title="Write the edited lines back into the video prompt"
          >
            {isSaving ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Save className="w-3.5 h-3.5" />
            )}
            Save
          </Button>
        </div>
      </div>
      <Textarea
        dir="auto"
        value={text}
        onChange={(e) => setDraft(e.target.value)}
        rows={Math.min(Math.max(lines.length, 2), 6)}
        placeholder="Character Name : dialog"
        className="min-h-[52px] text-xs"
      />
      {preview.added > 0 && (
        <p className="mt-1 text-[10px] text-amber-600 dark:text-amber-400">
          {preview.added} new line{preview.added === 1 ? "" : "s"} can't be saved — dialogs can only
          be edited or removed here, not added.
        </p>
      )}
    </div>
  );
}
