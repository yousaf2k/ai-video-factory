/**
 * QueueHeader component - Compact command bar: info row + controls row
 */
import React from 'react';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../ui/select';
import { QueueStatistics, ViewMode, QueueEta } from '../../types';
import {
  List,
  FolderOpen,
  CheckSquare,
  Square,
  Trash2,
  Pause,
  Play,
  Filter,
  RotateCw,
  Clock,
  AlertTriangle
} from 'lucide-react';

const ETA_CATEGORY_LABELS: Record<string, string> = {
  image: 'Images',
  video: 'Videos',
  narration: 'Narration',
  soundfx: 'Sound FX',
  music: 'Music',
  other: 'Other',
};

/** Humanize seconds: 45s / 12m 30s / 1h 23m */
function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

/** Tooltip text explaining what the ETA is based on */
function etaTooltip(eta: QueueEta): string {
  const lines = eta.breakdown.map(b =>
    `${ETA_CATEGORY_LABELS[b.category] ?? b.category}: ${b.count} × ~${formatDuration(b.avg_seconds)} (${b.samples} past runs)`
  );
  if (eta.unestimated > 0) {
    lines.push(`${eta.unestimated} item(s) not yet estimated (no past runs for their type)`);
  }
  lines.push('Estimated from median past generation times, adjusted for engine concurrency.');
  return lines.join('\n');
}

/** Local clock time the queue is expected to finish, from now + ETA */
function etaFinishTime(estimatedSeconds: number): string {
  return new Date(Date.now() + estimatedSeconds * 1000).toLocaleTimeString([], {
    hour: 'numeric',
    minute: '2-digit',
  });
}

/** "81 videos, 4 images" — item counts by generation type, zeros skipped */
function typeTooltip(statistics: QueueStatistics): string {
  const entries: Array<[string, number]> = [
    ['videos', statistics.videos],
    ['images', statistics.images],
    ['FLFI2V', statistics.flfi2v],
    ['narrations', statistics.narrations],
    ['backgrounds', statistics.backgrounds],
  ];
  const shown = entries.filter(([, n]) => n > 0);
  const parts = shown.map(([l, n]) => `${n} ${l}`);
  if (statistics.total_projects > 0) {
    parts.push(`${statistics.total_projects} project${statistics.total_projects > 1 ? 's' : ''}`);
  }
  return parts.length ? `Details: ${parts.join(', ')}` : '';
}

/** One inline count: colored dot + number + label */
function Count({
  count,
  label,
  dotClass,
  pulse,
}: {
  count: number;
  label: string;
  dotClass: string;
  pulse?: boolean;
}) {
  if (count <= 0) return null;
  return (
    <span className="flex items-center gap-1.5 whitespace-nowrap text-xs">
      <span className={`w-1.5 h-1.5 rounded-full ${dotClass} ${pulse ? 'animate-pulse' : ''}`}></span>
      <span className="font-semibold text-foreground tabular-nums">{count}</span>
      <span className="text-muted-foreground">{label}</span>
    </span>
  );
}

interface QueueHeaderProps {
  statistics: QueueStatistics;
  isPaused: boolean;
  viewMode: ViewMode;
  onViewModeChange: (mode: ViewMode) => void;
  selectedCount: number;
  totalCount: number;
  isAllSelected: boolean;
  onSelectAll: () => void;
  onDeselectAll: () => void;
  onCancelSelected: () => void;
  onClearSelected?: () => void;
  hasCancellableSelected?: boolean;
  hasClearableSelected?: boolean;
  hasPausableSelected?: boolean;
  hasResumableSelected?: boolean;
  onPauseSelected?: () => void;
  onResumeSelected?: () => void;
  hasRequeueableSelected?: boolean;
  onRequeueSelected?: () => void;
  onClearCompleted: () => void;
  onClearFailed: () => void;
  onClearCancelled: () => void;
  onPauseResume: () => void;
  statusFilter: string;
  onStatusFilterChange: (filter: string) => void;
  typeFilter: string;
  onTypeFilterChange: (filter: string) => void;
  wsConnected?: boolean;
}

export function QueueHeader({
  statistics,
  isPaused,
  viewMode,
  onViewModeChange,
  selectedCount,
  totalCount,
  isAllSelected,
  onSelectAll,
  onDeselectAll,
  onCancelSelected,
  onClearSelected,
  hasCancellableSelected = false,
  hasClearableSelected = false,
  hasPausableSelected = false,
  hasResumableSelected = false,
  onPauseSelected,
  onResumeSelected,
  hasRequeueableSelected = false,
  onRequeueSelected,
  onClearCompleted,
  onClearFailed,
  onClearCancelled,
  onPauseResume,
  statusFilter,
  onStatusFilterChange,
  typeFilter,
  onTypeFilterChange,
  wsConnected
}: QueueHeaderProps) {
  // Sentinel that never matches a menu item, so the Clear trigger always
  // shows its placeholder label no matter which action was last picked
  const clearMenuValue = 'clear';
  const handleClearMenu = (value: string) => {
    if (value === 'completed') onClearCompleted();
    else if (value === 'failed') onClearFailed();
    else if (value === 'cancelled') onClearCancelled();
  };
  const hasClearableDone = statistics.completed > 0 || statistics.failed > 0 || statistics.cancelled > 0;
  const hasSelectionActions =
    selectedCount > 0 &&
    (hasCancellableSelected || hasPausableSelected || hasResumableSelected || hasRequeueableSelected || hasClearableSelected);
  const showEta = statistics.eta && (statistics.queued + statistics.active) > 0 && statistics.eta.estimated_seconds > 0;

  return (
    <div className="sticky top-0 z-20 bg-background/90 backdrop-blur-md border-b border-border px-4 py-2.5 shadow-sm flex flex-col gap-2">
      {/* Info row: title, live, counts, ETA — all inline, flat */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 min-h-8">
        <h1 className="text-base font-semibold text-foreground">Queue</h1>

        {/* Live indicator */}
        <span
          className={`flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium border ${
            wsConnected
              ? 'bg-emerald-500/10 text-emerald-500 dark:text-emerald-400 border-emerald-500/20'
              : 'bg-muted/40 text-muted-foreground border-border/60'
          }`}
          title={wsConnected ? 'Real-time updates active' : 'Using polling (5s updates)'}
        >
          <span className={`w-1.5 h-1.5 rounded-full ${wsConnected ? 'bg-emerald-500 animate-pulse' : 'bg-gray-400'}`}></span>
          {wsConnected ? 'Live' : 'Polling'}
        </span>

        <div className="h-4 w-px bg-border" />

        {/* Counts inline */}
        {statistics.total > 0 && (
          <div
            className="flex flex-wrap items-center gap-x-3 gap-y-1"
            title={typeTooltip(statistics)}
          >
            <Count count={statistics.queued} label="queued" dotClass="bg-yellow-400" />
            <Count count={statistics.active} label="active" dotClass="bg-blue-500" pulse />
            <Count count={statistics.completed} label="done" dotClass="bg-green-500" />
            <Count count={statistics.failed} label="failed" dotClass="bg-red-500" />
            <Count count={statistics.cancelled} label="cancelled" dotClass="bg-gray-400" />
            <span className="text-xs text-muted-foreground whitespace-nowrap">
              <span className="font-semibold text-foreground tabular-nums">{statistics.total}</span> total
            </span>
          </div>
        )}

        {/* Inline ETA */}
        {showEta && (
          <span
            className="flex items-center gap-1.5 text-xs font-medium text-teal-600 dark:text-teal-300 whitespace-nowrap"
            title={etaTooltip(statistics.eta!)}
          >
            <Clock className="w-3.5 h-3.5" />
            ~{formatDuration(statistics.eta!.estimated_seconds)} left
            <span className="text-muted-foreground font-normal">
              · finishes ~{etaFinishTime(statistics.eta!.estimated_seconds)}
            </span>
            {statistics.eta!.unestimated > 0 && (
              <span className="align-top" title="Some items not yet estimated (no past runs)">+</span>
            )}
          </span>
        )}
      </div>

      {/* Why ComfyUI items are not starting: no server configured for their
          kind of asset, all matching servers offline, or all busy */}
      {statistics.comfyui_wait && (
        <div className="flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-700 dark:text-amber-300">
          <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
          <span>
            <span className="font-medium tabular-nums">{statistics.comfyui_wait.count}</span> ComfyUI item
            {statistics.comfyui_wait.count === 1 ? '' : 's'} waiting — {statistics.comfyui_wait.reason}. Manage servers
            under Configuration → ComfyUI Servers.
          </span>
        </div>
      )}

      {/* Controls row: selection, view, filters — queue actions right */}
      <div className="flex flex-wrap items-center gap-2">
        {isAllSelected ? (
          <button
            onClick={onDeselectAll}
            className="h-8 px-2.5 text-xs font-medium text-card-foreground/80 hover:bg-muted/40 rounded-lg transition-all flex items-center gap-1.5"
          >
            <CheckSquare className="w-4 h-4" />
            Deselect All
          </button>
        ) : (
          <button
            onClick={onSelectAll}
            className="h-8 px-2.5 text-xs font-medium text-card-foreground/80 hover:bg-muted/40 rounded-lg transition-all flex items-center gap-1.5"
          >
            <Square className="w-4 h-4" />
            Select All
          </button>
        )}

        <div className="h-5 w-px bg-border mx-0.5" />

        {/* View mode toggle */}
        <div className="flex items-center bg-muted/60 p-0.5 rounded-lg gap-0.5">
          <button
            onClick={() => onViewModeChange('flat')}
            className={`
              h-7 px-2.5 rounded-md text-xs font-medium transition-all flex items-center gap-1.5
              ${viewMode === 'flat' ? 'bg-card shadow-sm text-foreground' : 'text-muted-foreground hover:text-foreground'}
            `}
          >
            <List className="w-3.5 h-3.5" />
            Flat
          </button>
          <button
            onClick={() => onViewModeChange('grouped')}
            className={`
              h-7 px-2.5 rounded-md text-xs font-medium transition-all flex items-center gap-1.5
              ${viewMode === 'grouped' ? 'bg-card shadow-sm text-foreground' : 'text-muted-foreground hover:text-foreground'}
            `}
          >
            <FolderOpen className="w-3.5 h-3.5" />
            Grouped
          </button>
        </div>

        {/* Filters */}
        <div className="flex items-center bg-card border border-border/60 rounded-lg h-8 overflow-hidden">
          <div className="px-2 flex items-center bg-muted/40 h-full border-r border-border/60">
            <Filter className="w-3.5 h-3.5 text-gray-400" />
          </div>
          <Select value={statusFilter} onValueChange={onStatusFilterChange}>
            <SelectTrigger className="border-none bg-transparent shadow-none focus:ring-0 text-xs font-medium h-full pl-2 pr-3 text-card-foreground/80 w-auto hover:bg-muted/30 transition-colors gap-1">
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent className="bg-card text-card-foreground">
              <SelectItem value="all">All Status</SelectItem>
              <SelectItem value="active_queued">Active + Queued</SelectItem>
              <SelectItem value="queued">Queued</SelectItem>
              <SelectItem value="active">Active</SelectItem>
              <SelectItem value="completed">Completed</SelectItem>
              <SelectItem value="failed">Failed</SelectItem>
              <SelectItem value="cancelled">Cancelled</SelectItem>
            </SelectContent>
          </Select>

          <div className="w-px h-4 bg-border/60 self-center" />

          <Select value={typeFilter} onValueChange={onTypeFilterChange}>
            <SelectTrigger className="border-none bg-transparent shadow-none focus:ring-0 text-xs font-medium h-full pl-2 pr-3 text-card-foreground/80 w-auto hover:bg-muted/30 transition-colors gap-1">
              <SelectValue placeholder="Type" />
            </SelectTrigger>
            <SelectContent className="bg-card text-card-foreground">
              <SelectItem value="all">All Types</SelectItem>
              <SelectItem value="image">Images</SelectItem>
              <SelectItem value="video">Videos</SelectItem>
              <SelectItem value="narration">Audio</SelectItem>
              <SelectItem value="soundfx">Sound FX</SelectItem>
            </SelectContent>
          </Select>
        </div>

        {/* Queue actions, right-aligned */}
        <div className="ml-auto flex items-center gap-1">
          <button
            onClick={onPauseResume}
            className={`
              h-8 px-2.5 text-xs font-medium rounded-lg transition-all flex items-center gap-1.5
              ${isPaused
                ? 'text-green-600 hover:bg-green-500/10'
                : 'text-yellow-600 hover:bg-yellow-500/10'
              }
            `}
          >
            {isPaused ? (
              <>
                <Play className="w-3.5 h-3.5" />
                Resume
              </>
            ) : (
              <>
                <Pause className="w-3.5 h-3.5" />
                Pause
              </>
            )}
          </button>

          {/* Clear finished items — tucked into a menu instead of three buttons */}
          {hasClearableDone && (
            <Select value={clearMenuValue} onValueChange={handleClearMenu}>
              <SelectTrigger className="w-auto gap-1.5 px-2.5 h-8 rounded-lg border-border/60 bg-transparent shadow-none focus:ring-0 text-xs font-medium text-card-foreground/80 hover:bg-muted/40 transition-colors">
                <Trash2 className="w-3.5 h-3.5" />
                Clear
              </SelectTrigger>
              <SelectContent className="bg-card text-card-foreground">
                {statistics.completed > 0 && (
                  <SelectItem value="completed">Clear completed ({statistics.completed})</SelectItem>
                )}
                {statistics.failed > 0 && (
                  <SelectItem value="failed">Clear failed ({statistics.failed})</SelectItem>
                )}
                {statistics.cancelled > 0 && (
                  <SelectItem value="cancelled">Clear cancelled ({statistics.cancelled})</SelectItem>
                )}
              </SelectContent>
            </Select>
          )}
        </div>
      </div>

      {/* Bulk actions on the current selection, on their own line */}
      {hasSelectionActions && (
        <div className="flex flex-wrap items-center gap-1.5 bg-muted/30 rounded-lg p-1 pr-2.5 self-start">
          {hasCancellableSelected && (
            <button
              onClick={onCancelSelected}
              className="px-2.5 py-1 text-xs font-medium text-red-600 hover:bg-red-500/10 border border-red-500/30 rounded-md transition-all flex items-center gap-1.5"
            >
              <Pause className="w-3.5 h-3.5" />
              Cancel
            </button>
          )}
          {hasPausableSelected && onPauseSelected && (
            <button
              onClick={onPauseSelected}
              className="px-2.5 py-1 text-xs font-medium text-yellow-600 hover:bg-yellow-500/10 border border-yellow-500/30 rounded-md transition-all flex items-center gap-1.5"
            >
              <Pause className="w-3.5 h-3.5" />
              Pause
            </button>
          )}
          {hasResumableSelected && onResumeSelected && (
            <button
              onClick={onResumeSelected}
              className="px-2.5 py-1 text-xs font-medium text-green-600 hover:bg-green-500/10 border border-green-500/30 rounded-md transition-all flex items-center gap-1.5"
            >
              <Play className="w-3.5 h-3.5" />
              Resume
            </button>
          )}
          {hasRequeueableSelected && onRequeueSelected && (
            <button
              onClick={onRequeueSelected}
              className="px-2.5 py-1 text-xs font-medium text-blue-600 hover:bg-blue-500/10 border border-blue-500/30 rounded-md transition-all flex items-center gap-1.5"
            >
              <RotateCw className="w-3.5 h-3.5" />
              Requeue
            </button>
          )}
          {hasClearableSelected && onClearSelected && (
            <button
              onClick={onClearSelected}
              className="px-2.5 py-1 text-xs font-medium text-orange-600 hover:bg-orange-500/10 border border-orange-500/30 rounded-md transition-all flex items-center gap-1.5"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Clear
            </button>
          )}
          <span className="text-xs font-semibold text-muted-foreground whitespace-nowrap px-1">
            {selectedCount} selected
          </span>
        </div>
      )}
    </div>
  );
}

export default QueueHeader;
