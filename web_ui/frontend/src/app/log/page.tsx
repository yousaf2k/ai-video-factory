/**
 * Logs Page - structured view of pipeline logs.
 *
 * Phase 1: LLM call log. The top section lists LLM calls (inputs); selecting
 * one shows its full input/output in the bottom section. The center splitter
 * is draggable to resize the two sections. Rows can be filtered by
 * status/provider and individually or in bulk deleted via checkboxes.
 */
'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLLMLogs, useLLMLogDetail } from '../../hooks/useLLMLogs';
import { LLMLogEntrySummary } from '../../types';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { ConfirmDialog, useConfirmDialog } from '@/components/ui/confirm-dialog';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  Check,
  Copy,
  Loader2,
  MousePointerClick,
  RefreshCw,
  ScrollText,
  Trash2,
  X,
} from 'lucide-react';

const MIN_TOP_PERCENT = 15;
const MAX_TOP_PERCENT = 85;
const DEFAULT_TOP_PERCENT = 45;

const formatTime = (iso: string) => {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const time = d.toLocaleTimeString([], { hour12: false });
  if (d.toDateString() === new Date().toDateString()) return time;
  return `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })} ${time}`;
};

const formatChars = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

export default function LogPage() {
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [statusFilter, setStatusFilter] = useState<'all' | 'success' | 'error'>('all');
  const [providerFilter, setProviderFilter] = useState<string>('all');
  const {
    entries,
    total,
    isLoading,
    error,
    refetch,
    clearLogs,
    isClearing,
    deleteLogs,
    isDeleting,
    deleteLog,
  } = useLLMLogs({
    order: sortOrder,
    status: statusFilter === 'all' ? null : statusFilter,
    provider: providerFilter === 'all' ? null : providerFilter,
  });
  const { showDialog, dialogProps } = useConfirmDialog();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const { data: detail, isLoading: detailLoading } = useLLMLogDetail(selectedId);

  const [detailTab, setDetailTab] = useState<'output' | 'input' | 'raw_req' | 'raw_res'>('output');
  const [copied, setCopied] = useState(false);

  // Row selection (checkboxes) — ids of entries checked for bulk delete
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const allSelected = entries.length > 0 && entries.every((e) => selectedIds.has(e.id));
  const someSelected = entries.some((e) => selectedIds.has(e.id));

  const toggleSelectAll = () => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allSelected) {
        entries.forEach((e) => next.delete(e.id));
      } else {
        entries.forEach((e) => next.add(e.id));
      }
      return next;
    });
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  // Split state (top section height as % of the page), persisted to localStorage
  const [topPercent, setTopPercent] = useState(DEFAULT_TOP_PERCENT);
  const [isDragging, setIsDragging] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const topPercentRef = useRef(topPercent);
  topPercentRef.current = topPercent;

  // Restore split position and sort preference
  useEffect(() => {
    const saved = localStorage.getItem('log-split-percent');
    if (saved) {
      const v = parseFloat(saved);
      if (!isNaN(v) && v >= MIN_TOP_PERCENT && v <= MAX_TOP_PERCENT) {
        setTopPercent(v);
      }
    }
    const savedOrder = localStorage.getItem('log-sort-order');
    if (savedOrder === 'asc' || savedOrder === 'desc') {
      setSortOrder(savedOrder);
    }
  }, []);

  const toggleSortOrder = () => {
    setSortOrder((prev) => {
      const next = prev === 'desc' ? 'asc' : 'desc';
      localStorage.setItem('log-sort-order', next);
      return next;
    });
  };

  // Distinct providers present in the loaded entries (for the provider filter)
  const providers = useMemo(
    () => Array.from(new Set(entries.map((e) => e.provider).filter(Boolean))).sort(),
    [entries]
  );

  // Newest entry regardless of the current sort order (used for auto-select)
  const newestEntry = useMemo(() => {
    if (entries.length === 0) return null;
    return sortOrder === 'desc' ? entries[0] : entries[entries.length - 1];
  }, [entries, sortOrder]);

  // Auto-select the newest entry once the list loads
  useEffect(() => {
    if (!selectedId && newestEntry) {
      setSelectedId(newestEntry.id);
    }
  }, [selectedId, newestEntry]);

  // Drop the selection if the selected entry no longer exists (e.g. after Clear)
  useEffect(() => {
    if (selectedId && entries.length > 0 && !entries.some((e) => e.id === selectedId)) {
      setSelectedId(newestEntry?.id ?? null);
    }
    if (selectedId && entries.length === 0) {
      setSelectedId(null);
    }
  }, [entries, selectedId, newestEntry]);

  // Draggable splitter
  const handleDragStart = (e: React.MouseEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  useEffect(() => {
    if (!isDragging) return;

    const onMove = (e: MouseEvent) => {
      const rect = containerRef.current?.getBoundingClientRect();
      if (!rect || rect.height === 0) return;
      const pct = ((e.clientY - rect.top) / rect.height) * 100;
      setTopPercent(Math.min(MAX_TOP_PERCENT, Math.max(MIN_TOP_PERCENT, pct)));
    };
    const onUp = () => {
      setIsDragging(false);
      localStorage.setItem('log-split-percent', String(topPercentRef.current));
    };

    document.body.style.cursor = 'row-resize';
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      document.body.style.cursor = '';
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [isDragging]);

  const handleClear = async () => {
    const confirmed = await showDialog({
      title: 'Clear LLM Call Log',
      description: `Delete all ${total} LLM call log entries? This cannot be undone.`,
      type: 'delete',
      confirmText: 'Clear Log',
    });
    if (confirmed) {
      clearLogs();
      setSelectedId(null);
      setSelectedIds(new Set());
    }
  };

  const handleDeleteRow = async (entry: LLMLogEntrySummary) => {
    const confirmed = await showDialog({
      title: 'Delete Log Entry',
      description: `Delete the LLM call from ${new Date(entry.timestamp).toLocaleString()} (${entry.provider})? This cannot be undone.`,
      type: 'delete',
      confirmText: 'Delete',
    });
    if (confirmed) {
      deleteLog(entry.id);
      setSelectedIds((prev) => {
        const next = new Set(prev);
        next.delete(entry.id);
        return next;
      });
    }
  };

  const handleDeleteSelected = async () => {
    const count = selectedIds.size;
    const confirmed = await showDialog({
      title: 'Delete Selected Log Entries',
      description: `Delete ${count} selected LLM call log ${count === 1 ? 'entry' : 'entries'}? This cannot be undone.`,
      type: 'delete',
      confirmText: 'Delete',
    });
    if (confirmed) {
      deleteLogs(Array.from(selectedIds));
      setSelectedIds(new Set());
    }
  };

  const rawContent = (raw?: Record<string, unknown> | null) =>
    raw ? JSON.stringify(raw, null, 2) : '';

  const copyVisibleContent = useCallback(async () => {
    if (!detail) return;
    const content =
      detailTab === 'input'
        ? detail.prompt
        : detailTab === 'raw_req'
          ? rawContent(detail.raw_request)
          : detailTab === 'raw_res'
            ? rawContent(detail.raw_response)
            : detail.output || detail.error || '';
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard unavailable — ignore
    }
  }, [detail, detailTab]);

  return (
    <div
      ref={containerRef}
      className={`flex flex-col bg-background ${isDragging ? 'select-none' : ''}`}
      style={{ height: 'calc(100vh - 61px)' }}
    >
      {/* Toolbar */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b bg-card px-4 py-2">
        <div className="flex items-center gap-3">
          <h1 className="text-lg font-semibold text-foreground">Logs</h1>
          <div className="flex items-center rounded-md bg-muted p-0.5">
            <span className="rounded bg-background px-2.5 py-1 text-xs font-medium shadow-sm">
              LLM Calls
            </span>
          </div>
          {total > 0 && (
            <span className="text-xs text-muted-foreground">
              {total} call{total === 1 ? '' : 's'}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {/* Status filter */}
          <Select
            value={statusFilter}
            onValueChange={(v) => setStatusFilter(v as 'all' | 'success' | 'error')}
          >
            <SelectTrigger className="h-8 w-[120px] text-xs" title="Filter by status">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Statuses</SelectItem>
              <SelectItem value="success">Success</SelectItem>
              <SelectItem value="error">Error</SelectItem>
            </SelectContent>
          </Select>

          {/* Provider filter */}
          <Select
            value={providerFilter}
            onValueChange={(v) => setProviderFilter(v)}
            disabled={providers.length === 0}
          >
            <SelectTrigger className="h-8 w-[130px] text-xs" title="Filter by provider">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Providers</SelectItem>
              {providers.map((p) => (
                <SelectItem key={p} value={p}>
                  {p}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          {(statusFilter !== 'all' || providerFilter !== 'all') && (
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8"
              title="Reset filters"
              onClick={() => {
                setStatusFilter('all');
                setProviderFilter('all');
              }}
            >
              <X className="h-4 w-4" />
            </Button>
          )}

          {selectedIds.size > 0 && (
            <Button
              variant="destructive"
              size="sm"
              onClick={handleDeleteSelected}
              disabled={isDeleting}
              title="Delete the selected log entries"
            >
              {isDeleting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Trash2 className="h-4 w-4" />
              )}
              Delete Selected ({selectedIds.size})
            </Button>
          )}

          <Button variant="ghost" size="sm" onClick={() => refetch()} title="Refresh">
            <RefreshCw className="h-4 w-4" />
            Refresh
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={handleClear}
            disabled={isClearing || total === 0}
            className="text-destructive hover:text-destructive"
            title="Clear LLM call log"
          >
            {isClearing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
            Clear
          </Button>
        </div>
      </div>

      {/* Top section: list of LLM calls (inputs) */}
      <div className="shrink-0 overflow-y-auto" style={{ height: `${topPercent}%` }}>
        {isLoading ? (
          <div className="flex h-full items-center justify-center">
            <div className="text-center">
              <Loader2 className="mx-auto mb-2 h-6 w-6 animate-spin text-primary" />
              <p className="text-sm text-muted-foreground">Loading LLM calls...</p>
            </div>
          </div>
        ) : error ? (
          <div className="flex h-full items-center justify-center p-6">
            <div className="text-center">
              <AlertCircle className="mx-auto mb-2 h-6 w-6 text-destructive" />
              <p className="text-sm text-destructive">Failed to load LLM call log</p>
              <Button variant="outline" size="sm" className="mt-2" onClick={() => refetch()}>
                Retry
              </Button>
            </div>
          </div>
        ) : entries.length === 0 ? (
          <div className="flex h-full items-center justify-center p-6">
            <div className="max-w-md text-center">
              <ScrollText className="mx-auto mb-2 h-8 w-8 text-muted-foreground/40" />
              <h3 className="mb-1 font-medium text-foreground">
                {statusFilter !== 'all' || providerFilter !== 'all'
                  ? 'No LLM calls match the current filters'
                  : 'No LLM calls logged yet'}
              </h3>
              <p className="text-sm text-muted-foreground">
                {statusFilter !== 'all' || providerFilter !== 'all'
                  ? 'Try adjusting or resetting the status / provider filters.'
                  : 'Generate a story or video and every LLM request/response will appear here.'}
              </p>
            </div>
          </div>
        ) : (
          <>
            {/* Column header */}
            <div className="sticky top-0 z-10 flex items-center gap-3 border-b bg-card/95 px-4 py-1.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground backdrop-blur">
              <span className="flex w-4 shrink-0 items-center">
                <Checkbox
                  checked={allSelected ? true : someSelected ? 'indeterminate' : false}
                  onCheckedChange={toggleSelectAll}
                  className="h-3.5 w-3.5"
                  aria-label="Select all visible entries"
                  title="Select all visible entries"
                />
              </span>
              <span className="w-2 shrink-0" />
              <button
                onClick={toggleSortOrder}
                className="flex w-[88px] shrink-0 items-center gap-1 uppercase tracking-wide transition-colors hover:text-foreground"
                title={
                  sortOrder === 'desc'
                    ? 'Sorted newest first — click to sort oldest first'
                    : 'Sorted oldest first — click to sort newest first'
                }
              >
                Time
                {sortOrder === 'desc' ? <ArrowDown className="h-3 w-3" /> : <ArrowUp className="h-3 w-3" />}
              </button>
              <span className="w-24 shrink-0">Provider</span>
              <span className="w-52 shrink-0">Model</span>
              <span className="w-12 shrink-0 text-right">Dur</span>
              <span className="flex-1">Input Preview</span>
              <span className="w-14 shrink-0 text-right">Out</span>
              <span className="w-6 shrink-0" />
            </div>
            {entries.map((entry) => (
              <LogEntryRow
                key={entry.id}
                entry={entry}
                selected={entry.id === selectedId}
                checked={selectedIds.has(entry.id)}
                onSelect={() => setSelectedId(entry.id)}
                onToggleChecked={() => toggleSelect(entry.id)}
                onDelete={() => handleDeleteRow(entry)}
              />
            ))}
          </>
        )}
      </div>

      {/* Draggable center splitter */}
      <div
        role="separator"
        aria-orientation="horizontal"
        onMouseDown={handleDragStart}
        onDoubleClick={() => setTopPercent(DEFAULT_TOP_PERCENT)}
        className="group flex h-2 shrink-0 cursor-row-resize items-center justify-center border-y bg-muted/40 transition-colors hover:bg-primary/20"
        title="Drag to resize · double-click to reset"
      >
        <div className="h-0.5 w-12 rounded-full bg-border transition-colors group-hover:bg-primary/60" />
      </div>

      {/* Bottom section: detail of the selected call */}
      <div className="flex min-h-0 flex-1 flex-col">
        {!selectedId ? (
          <div className="flex h-full items-center justify-center">
            <div className="text-center text-muted-foreground">
              <MousePointerClick className="mx-auto mb-2 h-8 w-8 opacity-40" />
              <p className="text-sm">Select an LLM call above to view its input and output</p>
            </div>
          </div>
        ) : detailLoading || !detail ? (
          <div className="flex h-full items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-primary" />
          </div>
        ) : (
          <>
            {/* Detail header */}
            <div className="flex shrink-0 flex-wrap items-center gap-2 border-b px-4 py-2">
              <span className="rounded bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                {detail.provider}
              </span>
              <span className="max-w-[300px] truncate text-xs text-muted-foreground" title={detail.model}>
                {detail.model}
              </span>
              <span className="text-xs text-muted-foreground">·</span>
              <span className="text-xs tabular-nums text-muted-foreground" title={detail.timestamp}>
                {new Date(detail.timestamp).toLocaleString()}
              </span>
              <span className="text-xs text-muted-foreground">·</span>
              <span className="text-xs tabular-nums text-muted-foreground">
                {detail.elapsed_sec.toFixed(1)}s
              </span>
              <span className="text-xs text-muted-foreground">·</span>
              <span className="text-xs tabular-nums text-muted-foreground">
                {formatChars(detail.prompt_chars)} in / {formatChars(detail.output_chars)} out
              </span>
              {detail.response_format && (
                <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] uppercase text-muted-foreground">
                  {detail.response_format}
                </span>
              )}
              {detail.status === 'error' && (
                <span className="flex items-center gap-1 rounded bg-destructive/10 px-1.5 py-0.5 text-[10px] font-medium uppercase text-destructive">
                  <AlertCircle className="h-3 w-3" />
                  Error
                </span>
              )}

              <div className="ml-auto flex items-center gap-1">
                <Button
                  variant={detailTab === 'output' ? 'secondary' : 'ghost'}
                  size="sm"
                  onClick={() => setDetailTab('output')}
                >
                  Output
                </Button>
                <Button
                  variant={detailTab === 'input' ? 'secondary' : 'ghost'}
                  size="sm"
                  onClick={() => setDetailTab('input')}
                >
                  Input
                </Button>
                {detail.raw_request && (
                  <Button
                    variant={detailTab === 'raw_req' ? 'secondary' : 'ghost'}
                    size="sm"
                    onClick={() => setDetailTab('raw_req')}
                  >
                    Raw Request
                  </Button>
                )}
                {detail.raw_response && (
                  <Button
                    variant={detailTab === 'raw_res' ? 'secondary' : 'ghost'}
                    size="sm"
                    onClick={() => setDetailTab('raw_res')}
                  >
                    Raw Response
                  </Button>
                )}
                <Button variant="ghost" size="icon" onClick={copyVisibleContent} title="Copy">
                  {copied ? (
                    <Check className="h-4 w-4 text-green-600" />
                  ) : (
                    <Copy className="h-4 w-4" />
                  )}
                </Button>
              </div>
            </div>

            {/* Error banner */}
            {detail.status === 'error' && detail.error && (
              <div className="flex shrink-0 items-start gap-2 border-b bg-destructive/10 px-4 py-2">
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive" />
                <span className="break-words text-xs text-destructive">{detail.error}</span>
              </div>
            )}

            {/* Body */}
            <div className="min-h-0 flex-1 overflow-auto p-4">
              <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed text-foreground">
                {detailTab === 'input'
                  ? detail.prompt
                  : detailTab === 'raw_req'
                    ? rawContent(detail.raw_request) || 'No raw request recorded.'
                    : detailTab === 'raw_res'
                      ? rawContent(detail.raw_response) || 'No raw response recorded.'
                      : detail.status === 'error'
                        ? detail.error || 'No output — the call failed.'
                        : detail.output || ''}
              </pre>
            </div>
          </>
        )}
      </div>

      <ConfirmDialog {...dialogProps} />
    </div>
  );
}

interface LogEntryRowProps {
  entry: LLMLogEntrySummary;
  selected: boolean;
  checked: boolean;
  onSelect: () => void;
  onToggleChecked: () => void;
  onDelete: () => void;
}

function LogEntryRow({ entry, selected, checked, onSelect, onToggleChecked, onDelete }: LogEntryRowProps) {
  const isError = entry.status === 'error';
  return (
    // A div (not <button>) so the checkbox and delete icon can live inside it
    <div
      role="button"
      tabIndex={0}
      onClick={onSelect}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onSelect();
        }
      }}
      className={`flex w-full cursor-pointer items-center gap-3 border-l-2 px-4 py-1.5 text-left text-sm transition-colors ${
        selected
          ? 'border-l-primary bg-primary/10'
          : 'border-l-transparent hover:bg-muted/50'
      } ${checked ? 'bg-primary/5' : ''}`}
      title={entry.prompt_preview}
    >
      <span className="flex w-4 shrink-0 items-center" onClick={(e) => e.stopPropagation()}>
        <Checkbox
          checked={checked}
          onCheckedChange={onToggleChecked}
          className="h-3.5 w-3.5"
          aria-label={`Select log entry from ${formatTime(entry.timestamp)}`}
        />
      </span>
      <span
        className={`h-2 w-2 shrink-0 rounded-full ${
          isError ? 'bg-destructive' : 'bg-green-500'
        }`}
      />
      <span className="w-[88px] shrink-0 truncate font-mono text-xs tabular-nums text-muted-foreground">
        {formatTime(entry.timestamp)}
      </span>
      <span className="w-24 shrink-0 truncate text-xs font-medium text-foreground">
        {entry.provider}
      </span>
      <span className="w-52 shrink-0 truncate text-xs text-muted-foreground" title={entry.model}>
        {entry.model}
      </span>
      <span className="w-12 shrink-0 text-right font-mono text-xs tabular-nums text-muted-foreground">
        {entry.elapsed_sec.toFixed(1)}s
      </span>
      <span
        className={`flex-1 truncate text-xs ${isError ? 'italic text-destructive/80' : 'text-muted-foreground'}`}
      >
        {isError ? entry.error || entry.prompt_preview : entry.prompt_preview || '(empty prompt)'}
      </span>
      <span className="w-14 shrink-0 text-right font-mono text-xs tabular-nums text-muted-foreground">
        {formatChars(entry.output_chars)}
      </span>
      <span className="flex w-6 shrink-0 items-center justify-end" onClick={(e) => e.stopPropagation()}>
        <Button
          variant="ghost"
          size="icon"
          className="h-6 w-6 text-muted-foreground/60 hover:text-destructive"
          onClick={onDelete}
          title="Delete this log entry"
        >
          <Trash2 className="h-3.5 w-3.5" />
        </Button>
      </span>
    </div>
  );
}
