'use client';

import React, { useState, useEffect, useMemo } from 'react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { api } from '@/services/api';
import { AssetEntry, ProjectCharacterSheet } from '@/types';
import { flattenTree } from './assetUtils';
import { Search, Image as ImageIcon, FolderOpen, Users } from 'lucide-react';
import { cn } from '@/lib/utils';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

interface AssetPickerDialogProps {
  open: boolean;
  onClose: () => void;
  /** Called with the picked entry; the dialog closes itself beforehand */
  onSelect: (entry: AssetEntry) => void;
  title?: string;
  /** Current project ID (excluded from the "Other Projects" character sheets tab) */
  projectId?: string;
  /** When true, adds a tab to pick character reference sheet images from other projects */
  allowOtherProjectCharacters?: boolean;
}

/**
 * Generic Asset Library image picker: category tree + text search on top,
 * thumbnail grid below. Optionally includes an "Other Projects' Characters"
 * tab so character reference sheets can be reused across projects.
 */
export default function AssetPickerDialog({
  open,
  onClose,
  onSelect,
  title = 'Choose from Asset Library',
  projectId,
  allowOtherProjectCharacters = false,
}: AssetPickerDialogProps) {
  const [sourceTab, setSourceTab] = useState<'library' | 'project_characters'>('library');
  const [categories, setCategories] = useState<{ value: string; label: string }[]>([]);
  const [cat, setCat] = useState('i');
  const [entries, setEntries] = useState<AssetEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState('');

  // Other projects' character reference sheets
  const [projectSheets, setProjectSheets] = useState<ProjectCharacterSheet[]>([]);
  const [sheetsLoading, setSheetsLoading] = useState(false);
  const [selectedProjectId, setSelectedProjectId] = useState<string>('all');
  const [sheetSearch, setSheetSearch] = useState('');

  // Image categories only (value "i" or "i/...")
  useEffect(() => {
    if (!open) return;
    api
      .getAssetTree()
      .then((tree) => {
        const opts = flattenTree(tree as never).filter(
          (o) => o.value === 'i' || o.value.startsWith('i/')
        );
        setCategories(opts.length > 0 ? opts : [{ value: 'i', label: 'Images' }]);
      })
      .catch(() => setCategories([{ value: 'i', label: 'Images' }]));
  }, [open]);

  const loadEntries = useMemo(
    () =>
      async (category: string, query: string) => {
        setLoading(true);
        try {
          if (query.trim()) {
            setEntries(await api.searchAssets(query.trim(), undefined, 'image'));
          } else {
            setEntries(await api.listAssets(category));
          }
        } catch (error) {
          console.error('Failed to fetch library assets:', error);
          setEntries([]);
        } finally {
          setLoading(false);
        }
      },
    []
  );

  useEffect(() => {
    if (!open || sourceTab !== 'library') return;
    loadEntries(cat, search);
  }, [open, sourceTab, cat, search, loadEntries]);

  useEffect(() => {
    if (!open || !allowOtherProjectCharacters) return;
    let cancelled = false;
    setSheetsLoading(true);
    api
      .getProjectCharacterSheets(projectId)
      .then((sheets) => {
        if (!cancelled) setProjectSheets(sheets);
      })
      .catch((error) => {
        console.error('Failed to fetch project character sheets:', error);
        if (!cancelled) setProjectSheets([]);
      })
      .finally(() => {
        if (!cancelled) setSheetsLoading(false);
      });
    return () => { cancelled = true; };
  }, [open, allowOtherProjectCharacters, projectId]);

  const projectOptions = useMemo(() => {
    const map = new Map<string, { id: string; title: string; count: number }>();
    projectSheets.forEach((s) => {
      const existing = map.get(s.project_id);
      if (existing) {
        existing.count += 1;
      } else {
        map.set(s.project_id, { id: s.project_id, title: s.project_title, count: 1 });
      }
    });
    return Array.from(map.values());
  }, [projectSheets]);

  const filteredProjectSheets = useMemo(() => {
    const q = sheetSearch.trim().toLowerCase();
    return projectSheets.filter((s) => {
      if (selectedProjectId !== 'all' && s.project_id !== selectedProjectId) return false;
      if (!q) return true;
      return (
        s.character_name.toLowerCase().includes(q) ||
        s.title.toLowerCase().includes(q) ||
        s.project_title.toLowerCase().includes(q) ||
        s.project_id.toLowerCase().includes(q)
      );
    });
  }, [projectSheets, selectedProjectId, sheetSearch]);

  const mediaUrl = (entry: { url: string; thumb_url?: string | null }) =>
    `${API_BASE}${entry.thumb_url || entry.url}`;

  const handlePick = (entry: AssetEntry) => {
    onSelect(entry);
    onClose();
  };

  const handlePickProjectSheet = (sheet: ProjectCharacterSheet) => {
    const filename = sheet.ref.split('/').pop() || '';
    const dot = filename.lastIndexOf('.');
    const ext = dot >= 0 ? filename.slice(dot) : '.png';
    const asEntry: AssetEntry = {
      ref: sheet.ref,
      id: sheet.ref,
      title: `${sheet.title} (${sheet.project_title})`,
      type: 'image',
      letter: 'i',
      cat: 'i',
      category: sheet.project_title,
      filename,
      ext,
      url: sheet.url,
      thumb_url: sheet.thumb_url ?? sheet.url,
      size_bytes: sheet.size_bytes ?? 0,
      modified_at: sheet.modified_at ?? null,
    };
    handlePick(asEntry);
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-w-3xl h-[70vh] flex flex-col p-0 overflow-hidden bg-card border-border">
        <DialogHeader className="px-4 pt-4 pb-3 border-b border-border/60">
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>

        {allowOtherProjectCharacters && (
          <div className="flex gap-1 px-4 pt-2 border-b border-border/60 bg-muted/20">
            <button
              type="button"
              onClick={() => setSourceTab('library')}
              className={cn(
                'inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 -mb-px transition-colors',
                sourceTab === 'library'
                  ? 'border-primary text-primary'
                  : 'border-transparent text-muted-foreground hover:text-foreground'
              )}
            >
              <FolderOpen className="w-3.5 h-3.5" />
              Asset Library
            </button>
            <button
              type="button"
              onClick={() => setSourceTab('project_characters')}
              className={cn(
                'inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 -mb-px transition-colors',
                sourceTab === 'project_characters'
                  ? 'border-primary text-primary'
                  : 'border-transparent text-muted-foreground hover:text-foreground'
              )}
            >
              <Users className="w-3.5 h-3.5" />
              Other Projects&apos; Characters
              {!sheetsLoading && projectSheets.length > 0 && (
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-muted text-muted-foreground">
                  {projectSheets.length}
                </span>
              )}
            </button>
          </div>
        )}

        {sourceTab === 'library' ? (
          <>
            <div className="flex gap-2 px-4 py-3 border-b border-border/60">
              <select
                className="h-9 rounded-md border border-input bg-background px-2 text-xs shadow-sm focus:outline-none focus:ring-1 focus:ring-primary max-w-[220px]"
                value={cat}
                onChange={(e) => { setCat(e.target.value); setSearch(''); }}
                disabled={!!search.trim()}
              >
                {categories.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
              <div className="relative flex-1">
                <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search the whole library…"
                  className="h-9 pl-8 text-xs"
                />
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-4 bg-muted/10">
              {loading ? (
                <div className="h-32 flex items-center justify-center text-sm text-muted-foreground">
                  Loading library…
                </div>
              ) : entries.length === 0 ? (
                <div className="h-32 flex flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                  <ImageIcon className="w-8 h-8 opacity-40" />
                  {search.trim() ? 'No images match your search.' : 'No images in this category.'}
                </div>
              ) : (
                <div className="grid grid-cols-3 md:grid-cols-4 gap-3">
                  {entries.map((entry) => (
                    <button
                      key={entry.ref}
                      onClick={() => handlePick(entry)}
                      title={entry.title}
                      className="group relative rounded-lg overflow-hidden border border-border/50 bg-black/20 hover:border-primary/60 transition-colors focus:outline-none focus:ring-2 focus:ring-primary"
                    >
                      <img
                        src={mediaUrl(entry)}
                        alt={entry.title}
                        loading="lazy"
                        className="w-full aspect-square object-cover"
                      />
                      <div className="absolute inset-x-0 bottom-0 bg-black/60 px-2 py-1 text-[10px] text-white truncate text-left opacity-0 group-hover:opacity-100 transition-opacity">
                        {entry.title}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </>
        ) : (
          <>
            <div className="flex gap-2 px-4 py-3 border-b border-border/60">
              <select
                className="h-9 rounded-md border border-input bg-background px-2 text-xs shadow-sm focus:outline-none focus:ring-1 focus:ring-primary max-w-[260px]"
                value={selectedProjectId}
                onChange={(e) => setSelectedProjectId(e.target.value)}
              >
                <option value="all">All other projects ({projectOptions.length})</option>
                {projectOptions.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title} ({p.count})
                  </option>
                ))}
              </select>
              <div className="relative flex-1">
                <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={sheetSearch}
                  onChange={(e) => setSheetSearch(e.target.value)}
                  placeholder="Filter by character or project name…"
                  className="h-9 pl-8 text-xs"
                />
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-4 bg-muted/10">
              {sheetsLoading ? (
                <div className="h-32 flex items-center justify-center text-sm text-muted-foreground">
                  Loading character sheets from other projects…
                </div>
              ) : filteredProjectSheets.length === 0 ? (
                <div className="h-32 flex flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                  <Users className="w-8 h-8 opacity-40" />
                  {sheetSearch.trim()
                    ? 'No character sheets match your search.'
                    : 'No character reference sheets found in other projects.'}
                </div>
              ) : (
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
                  {filteredProjectSheets.map((sheet) => (
                    <button
                      key={`${sheet.ref}-${sheet.character_name}-${sheet.variant}`}
                      onClick={() => handlePickProjectSheet(sheet)}
                      title={`${sheet.title} — ${sheet.project_title}`}
                      className="group flex flex-col rounded-lg overflow-hidden border border-border/50 bg-card hover:border-primary/60 transition-colors text-left focus:outline-none focus:ring-2 focus:ring-primary"
                    >
                      <div className="w-full aspect-square bg-black/20 overflow-hidden">
                        <img
                          src={mediaUrl(sheet)}
                          alt={sheet.title}
                          loading="lazy"
                          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-200"
                        />
                      </div>
                      <div className="px-2 py-1.5 border-t border-border/40 w-full">
                        <div className="text-xs font-medium text-foreground truncate">
                          {sheet.title}
                        </div>
                        <div className="text-[10px] text-muted-foreground truncate">
                          {sheet.project_title}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
