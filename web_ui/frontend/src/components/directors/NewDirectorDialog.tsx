/**
 * NewDirectorDialog component - Create a new director prompt file
 *
 * Collects a director name and a target category (an existing one, a new
 * category, or the type root). The parent performs the create and reports
 * the created ids so the new file can be selected in the editor.
 */
import { useEffect, useMemo, useState } from "react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { DirectorCategory } from "@/types";

export type DirectorType = "master_script" | "scenes" | "shots";

interface NewDirectorDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  directorType: DirectorType;
  categories: DirectorCategory[];
  defaultCategoryId: string | null;
  creating: boolean;
  onCreate: (args: { categoryId: string; fileId: string; content: string }) => Promise<boolean>;
}

/** Sentinel Select value for the "create a new category" option */
const NEW_CATEGORY = "__new__";

/** Turn free text into a safe filesystem segment (snake_case). */
function sanitizeSegment(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "_")
    .replace(/[^a-z0-9_-]/g, "")
    .replace(/_+/g, "_");
}

const isValidSegment = (s: string) => /^[a-z0-9][a-z0-9_-]*$/.test(s);

/** Minimal runnable scaffold. Ends with {USER_INPUT} — the project's director
 * content invariant requires nothing after the last placeholder. */
function starterContent(type: DirectorType, title: string): string {
  const label = title.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  if (type === "master_script") {
    return [
      `You are the ${label} master script director for an AI video generation pipeline.`,
      "Write the master script (the story the scenes will be built from) in this style.",
      "",
      "## Rules",
      "- Tell the complete story: premise, cast, acts and key beats — scenes come later.",
      "- Compose shared prompt files with {{include:name}} directives when needed.",
      "",
      "## User's Idea",
      "{USER_INPUT}",
      "",
    ].join("\n");
  }
  if (type === "scenes") {
    return [
      `You are the ${label} scene director for an AI video generation pipeline.`,
      "Turn the master script into a complete scene breakdown in this style.",
      "",
      "## Rules",
      "- Keep tone, pacing and visual style consistent with the director's premise.",
      "- Compose shared prompt files with {{include:name}} directives when needed.",
      "",
      "## User's Idea",
      "{USER_INPUT}",
      "",
    ].join("\n");
  }
  return [
    `You are the ${label} shots director for an AI video generation pipeline.`,
    "Break the user's idea into shot-by-shot video prompts in this style.",
    "",
    "## Rules",
    "- One shot block per clip, each with camera movement and motion description.",
    "- Compose shared prompt files with {{include:name}} directives when needed.",
    "",
    "## User's Idea",
    "{USER_INPUT}",
    "",
  ].join("\n");
}

export function NewDirectorDialog({
  open,
  onOpenChange,
  directorType,
  categories,
  defaultCategoryId,
  creating,
  onCreate,
}: NewDirectorDialogProps) {
  const [categoryChoice, setCategoryChoice] = useState<string>(defaultCategoryId ?? "_root");
  const [newCategory, setNewCategory] = useState("");
  const [name, setName] = useState("");

  // Reset every time the dialog opens
  useEffect(() => {
    if (open) {
      setCategoryChoice(defaultCategoryId ?? "_root");
      setNewCategory("");
      setName("");
    }
  }, [open, defaultCategoryId]);

  const sanitizedNewCategory = useMemo(() => sanitizeSegment(newCategory), [newCategory]);
  const sanitizedName = useMemo(() => sanitizeSegment(name), [name]);

  const usingNewCategory = categoryChoice === NEW_CATEGORY;
  const categoryValid = !usingNewCategory || isValidSegment(sanitizedNewCategory);
  const nameValid = isValidSegment(sanitizedName);

  // Directory part of the id: existing category id, the new category, or the
  // type root ("General" / _root maps to no category prefix)
  const categoryDir = usingNewCategory
    ? sanitizedNewCategory
    : categoryChoice === "_root"
      ? ""
      : categoryChoice;
  const directorId = categoryDir ? `${categoryDir}/${sanitizedName}` : sanitizedName;
  const pathPreview = directorType + "/" + (directorId || "...") + ".md";

  const canSubmit = categoryValid && nameValid && !creating;

  const handleSubmit = async () => {
    if (!canSubmit) return;
    const ok = await onCreate({
      categoryId: usingNewCategory ? sanitizedNewCategory : categoryChoice,
      fileId: sanitizedName,
      content: starterContent(directorType, sanitizedName),
    });
    if (ok) onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>New {directorType.replace("_", " ")} director</DialogTitle>
          <DialogDescription>
            Creates a {directorType.replace("_", " ")} director markdown file. You can edit its prompt right after.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-2">
          <div className="space-y-1.5">
            <Label htmlFor="new-director-category">Category</Label>
            <Select value={categoryChoice} onValueChange={setCategoryChoice}>
              <SelectTrigger id="new-director-category" className="h-9">
                <SelectValue placeholder="Pick a category" />
              </SelectTrigger>
              <SelectContent>
                {categories.map((cat) => (
                  <SelectItem key={cat.id} value={cat.id}>
                    {cat.name}
                  </SelectItem>
                ))}
                <SelectItem value={NEW_CATEGORY}>New category…</SelectItem>
              </SelectContent>
            </Select>
          </div>

          {usingNewCategory && (
            <div className="space-y-1.5">
              <Label htmlFor="new-director-new-category">New category name</Label>
              <Input
                id="new-director-new-category"
                value={newCategory}
                onChange={(e) => setNewCategory(e.target.value)}
                placeholder="e.g. documentary"
                className="h-9"
                autoFocus
              />
              {newCategory && !categoryValid && (
                <p className="text-xs text-destructive">
                  Use letters, numbers, &quot;-&quot; or &quot;_&quot; (no leading underscore).
                </p>
              )}
            </div>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="new-director-name">Director name</Label>
            <Input
              id="new-director-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. cyberpunk_noir"
              className="h-9"
              onKeyDown={(e) => {
                if (e.key === "Enter" && canSubmit) handleSubmit();
              }}
            />
            {name && !nameValid && (
              <p className="text-xs text-destructive">
                Use letters, numbers, &quot;-&quot; or &quot;_&quot; (no leading underscore).
              </p>
            )}
          </div>

          <p className="text-xs text-muted-foreground truncate" title={pathPreview}>
            Will be created as <code className="font-mono">{pathPreview}</code>
          </p>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={creating}>
            Cancel
          </Button>
          <Button onClick={handleSubmit} disabled={!canSubmit}>
            {creating ? "Creating..." : "Create Director"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
