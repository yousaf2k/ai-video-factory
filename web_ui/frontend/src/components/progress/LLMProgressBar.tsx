'use client';

/**
 * Live progress for LLM story, scene and shot generation: overall percent,
 * the stage being written, elapsed time and an ETA that counts down between
 * server updates. Hidden when idle; a finished run stays visible briefly.
 */
import { useEffect, useState } from 'react';
import { CheckCircle2, Clock, Loader2, XCircle } from 'lucide-react';
import type { LLMProgressState } from '@/types';
import { cn } from '@/lib/utils';

const TASK_LABEL: Record<string, string> = {
  story: 'Generating story',
  script: 'Writing master script',
  scenes: 'Generating scenes',
  shots: 'Planning shots',
};

/** How long a finished run stays on screen. */
const FINISHED_VISIBLE_MS = 8000;

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '—';
  const total = Math.max(0, Math.round(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m`;
  if (m > 0) return `${m}m ${String(s).padStart(2, '0')}s`;
  return `${s}s`;
}

export function LLMProgressBar({ progress }: { progress: LLMProgressState | null }) {
  // Ticks once a second so elapsed time and ETA stay live between server updates
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  if (!progress || progress.status === 'idle') return null;

  const running = progress.status === 'running';
  const completed = progress.status === 'completed';
  const failed = progress.status === 'failed';
  if (!running && now - progress.received_at > FINISHED_VISIBLE_MS) return null;

  const sinceReceived = Math.max(0, (now - progress.received_at) / 1000);
  const elapsed = (progress.elapsed_seconds ?? 0) + (running ? sinceReceived : 0);
  const eta =
    running && progress.eta_seconds != null
      ? Math.max(0, progress.eta_seconds - sinceReceived)
      : null;
  const percent = Math.min(100, Math.max(0, progress.percent ?? 0));
  const stages = progress.stages ?? [];
  const currentIndex = progress.stage_index ?? 0;

  const title = TASK_LABEL[progress.task ?? ''] ?? 'Generating';

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        'rounded-xl border p-4 shadow-sm',
        failed && 'border-red-500/30 bg-red-500/5',
        completed && 'border-emerald-500/30 bg-emerald-500/5',
        running && 'border-blue-500/30 bg-blue-500/5'
      )}
    >
      <div className="flex items-center justify-between gap-3 mb-2">
        <div className="flex items-center gap-2 min-w-0">
          {running && <Loader2 className="w-4 h-4 animate-spin text-blue-500 shrink-0" />}
          {completed && <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />}
          {failed && <XCircle className="w-4 h-4 text-red-500 shrink-0" />}
          <span className="text-sm font-semibold truncate">
            {failed ? `${title} failed` : completed ? `${title} — done` : title}
          </span>
          {running && progress.stage && (
            <span className="text-xs text-muted-foreground truncate">
              · {currentIndex}/{progress.stage_count} {progress.stage}
            </span>
          )}
        </div>
        <span className="text-sm font-bold tabular-nums shrink-0">{Math.floor(percent)}%</span>
      </div>

      <div
        role="progressbar"
        aria-label={title}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(percent)}
        className="h-2.5 w-full overflow-hidden rounded-full bg-muted"
      >
        <div
          className={cn(
            'h-full rounded-full transition-[width] duration-500 ease-out',
            failed ? 'bg-red-500' : completed ? 'bg-emerald-500' : 'bg-blue-500'
          )}
          style={{ width: `${percent}%` }}
        />
      </div>

      {stages.length > 1 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {stages.map((name, i) => {
            const done = completed || i + 1 < currentIndex;
            const active = running && i + 1 === currentIndex;
            return (
              <span
                key={`${name}-${i}`}
                className={cn(
                  'text-[11px] px-2 py-0.5 rounded-full border',
                  done && 'bg-emerald-500/15 border-emerald-500/30 text-emerald-600',
                  active && 'bg-blue-500/15 border-blue-500/30 text-blue-600 font-semibold',
                  !done && !active && 'text-muted-foreground border-border'
                )}
              >
                {done ? '✓ ' : ''}
                {name}
              </span>
            );
          })}
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground tabular-nums">
        {running && progress.detail && <span>{progress.detail}</span>}
        <span className="inline-flex items-center gap-1">
          <Clock className="w-3 h-3" />
          Elapsed {formatDuration(elapsed)}
        </span>
        {running && (
          <span className="font-medium text-foreground/80">
            ETA {eta == null ? 'calculating…' : `~${formatDuration(eta)}`}
          </span>
        )}
        {completed && <span>Finished in {formatDuration(elapsed)}</span>}
        {failed && progress.error && (
          <span className="text-red-600 break-all">{progress.error}</span>
        )}
      </div>
    </div>
  );
}

export default LLMProgressBar;
