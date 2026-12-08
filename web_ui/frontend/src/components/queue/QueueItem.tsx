/**
 * QueueItem component - Individual queue item card
 * Dark-native styling: status accent stripe, translucent badges, compact meta.
 */
import React, { useState } from 'react';
import { QueueItem as QueueItemType, QueueItemStatus, GenerationType } from '../../types';
import { useComfyUIServerName } from '@/hooks/useComfyUIServers';
import {
  Clock,
  Play,
  Check,
  X,
  GripVertical,
  StopCircle,
  RotateCw,
  Pause
} from 'lucide-react';

interface QueueItemProps {
  item: QueueItemType;
  isSelected?: boolean;
  onSelect?: (itemId: string) => void;
  onCancel?: (itemId: string) => void;
  onRequeue?: (itemId: string) => void;
  onForceStart?: (itemId: string) => void;
  onImageClick?: (itemId: string) => void;
  dragListeners?: Record<string, any>;
  dragAttributes?: Record<string, any>;
}

export function QueueItem({ item, isSelected, onSelect, onCancel, onRequeue, onForceStart, onImageClick, dragListeners, dragAttributes }: QueueItemProps) {
  // Which ComfyUI server is rendering this item (empty for other engines)
  const comfyServerName = useComfyUIServerName(item.comfyui_server_id);

  const getImageUrl = () => {
    if (!item.shot_index || !item.project_id) return null;
    const padded = String(item.shot_index).padStart(3, '0');
    if (item.generation_type === GenerationType.THEN_IMAGE) {
      return `/api/projects/${item.project_id}/images/shot_${padded}_then_001.png`;
    }
    if (item.generation_type === GenerationType.NOW_IMAGE) {
      return `/api/projects/${item.project_id}/images/shot_${padded}_now_001.png`;
    }
    return `/api/projects/${item.project_id}/images/shot_${padded}_001.png`;
  };
  const [isDragging, setIsDragging] = useState(false);

  const getStatusIcon = () => {
    switch (item.status) {
      case QueueItemStatus.QUEUED:
        return <Clock className="w-4 h-4 text-muted-foreground/80" />;
      case QueueItemStatus.ACTIVE:
        return <Play className="w-4 h-4 text-blue-400" />;
      case QueueItemStatus.COMPLETED:
        return <Check className="w-4 h-4 text-green-500" />;
      case QueueItemStatus.CANCELLED:
        return <X className="w-4 h-4 text-muted-foreground/80" />;
      case QueueItemStatus.FAILED:
        return <X className="w-4 h-4 text-red-500" />;
      case QueueItemStatus.PAUSED:
        return <Pause className="w-4 h-4 text-yellow-500" />;
      default:
        return null;
    }
  };

  /** Colored left accent stripe conveying status at a glance */
  const getStatusAccent = () => {
    switch (item.status) {
      case QueueItemStatus.ACTIVE:
        return 'border-l-blue-500';
      case QueueItemStatus.COMPLETED:
        return 'border-l-green-500';
      case QueueItemStatus.CANCELLED:
        return 'border-l-gray-600';
      case QueueItemStatus.FAILED:
        return 'border-l-red-500';
      case QueueItemStatus.PAUSED:
        return 'border-l-yellow-500';
      default:
        return 'border-l-border';
    }
  };

  const getGenerationTypeLabel = () => {
    switch (item.generation_type) {
      case GenerationType.IMAGE:
        return 'Image';
      case GenerationType.THEN_IMAGE:
        return 'THEN Image';
      case GenerationType.NOW_IMAGE:
        return 'NOW Image';
      case GenerationType.VIDEO:
        return 'Video';
      case GenerationType.MEETING_VIDEO:
        return 'Meeting Video';
      case GenerationType.DEPARTURE_VIDEO:
        return 'Departure Video';
      case GenerationType.NARRATION:
        return 'Narration';
      case GenerationType.BACKGROUND:
        return 'Background';
      case GenerationType.SOUNDFX:
        return 'Sound FX';
      case GenerationType.MUSIC:
        return 'Music';
      case GenerationType.ASSET_IMAGE:
        return 'Asset Image';
      case GenerationType.ASSET_VIDEO:
        return 'Asset Video';
      default:
        return 'Unknown';
    }
  };

  /** Dark-native translucent badge tints (light pastels wash out on dark) */
  const getGenerationTypeColor = () => {
    switch (item.generation_type) {
      case GenerationType.IMAGE:
      case GenerationType.THEN_IMAGE:
      case GenerationType.NOW_IMAGE:
      case GenerationType.ASSET_IMAGE:
        return 'bg-purple-500/10 text-purple-300 border-purple-500/25';
      case GenerationType.VIDEO:
      case GenerationType.MEETING_VIDEO:
      case GenerationType.DEPARTURE_VIDEO:
      case GenerationType.ASSET_VIDEO:
        return 'bg-blue-500/10 text-blue-300 border-blue-500/25';
      case GenerationType.NARRATION:
        return 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25';
      case GenerationType.BACKGROUND:
        return 'bg-orange-500/10 text-orange-300 border-orange-500/25';
      case GenerationType.SOUNDFX:
        return 'bg-yellow-500/10 text-yellow-300 border-yellow-500/25';
      case GenerationType.MUSIC:
        return 'bg-fuchsia-500/10 text-fuchsia-300 border-fuchsia-500/25';
      default:
        return 'bg-muted/40 text-muted-foreground border-border/60';
    }
  };

  const canCancel = item.status === QueueItemStatus.QUEUED || item.status === QueueItemStatus.ACTIVE || item.status === QueueItemStatus.PAUSED;
  const canRequeue = item.status === QueueItemStatus.FAILED || item.status === QueueItemStatus.CANCELLED;
  const canForceStart = [QueueItemStatus.QUEUED, QueueItemStatus.FAILED, QueueItemStatus.CANCELLED, QueueItemStatus.PAUSED].includes(item.status);

  const formatTime = (dateStr?: string) => {
    if (!dateStr) return null;
    try {
      return new Date(dateStr).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch (e) {
      return null;
    }
  };

  const formatFullDate = (dateStr?: string) => {
    if (!dateStr) return 'N/A';
    try {
      return new Date(dateStr).toLocaleString();
    } catch (e) {
      return 'N/A';
    }
  };

  const getDuration = () => {
    if (!item.started_at || !item.completed_at) return null;
    try {
      const start = new Date(item.started_at).getTime();
      const end = new Date(item.completed_at).getTime();
      const diffSec = Math.floor((end - start) / 1000);
      if (diffSec < 0) return null;
      const minutes = Math.floor(diffSec / 60);
      const seconds = diffSec % 60;
      return minutes > 0 ? `${minutes}m ${seconds}s` : `${seconds}s`;
    } catch (e) {
      return null;
    }
  };

  const created = formatTime(item.created_at);
  const started = formatTime(item.started_at);
  const ended = formatTime(item.completed_at);
  const duration = getDuration();

  return (
    <div
      className={`
        relative bg-card/40 backdrop-blur-sm rounded-xl border border-border/60 border-l-[3px] shadow-sm hover:shadow-md hover:bg-card/60 hover:-translate-y-0.5 transition-all duration-200
        ${isSelected ? 'ring-2 ring-primary border-primary' : `${getStatusAccent()} hover:border-border/80`}
        ${isDragging ? 'opacity-50 shadow-lg' : ''}
      `}
    >
      <div className="flex items-center gap-2.5 px-3 py-2.5">
        {/* Drag handle */}
        <div
          className="cursor-grab active:cursor-grabbing text-muted-foreground/60 hover:text-muted-foreground"
          {...dragAttributes}
          {...dragListeners}
        >
          <GripVertical className="w-4.5 h-4.5" />
        </div>

        {/* Checkbox */}
        {onSelect && (
          <input
            type="checkbox"
            checked={isSelected}
            onChange={() => onSelect(item.item_id)}
            className="w-4 h-4 rounded border-gray-600 bg-card text-primary focus:ring-primary cursor-pointer"
          />
        )}

        {/* Status icon */}
        <div className="flex-shrink-0 w-5 flex justify-center">
          {getStatusIcon()}
        </div>

        {/* Action buttons — always rendered (invisible but spaced when not
            applicable) so every card has the same layout */}
        {onCancel && (
          <button
            onClick={() => onCancel(item.item_id)}
            disabled={!canCancel}
            title={canCancel ? "Cancel generation" : "Cannot cancel this item"}
            className={`flex-shrink-0 p-1 rounded-lg transition-all border border-transparent ${
              canCancel
                ? 'text-muted-foreground/70 hover:text-red-500 hover:bg-red-500/10 hover:border-red-500/25'
                : 'opacity-0 pointer-events-none'
            }`}
          >
            <StopCircle className="w-4.5 h-4.5" />
          </button>
        )}

        {onForceStart && (
          <button
            onClick={() => onForceStart(item.item_id)}
            disabled={!canForceStart}
            title={canForceStart ? "Force Start immediately" : "Cannot force start this item"}
            className={`flex-shrink-0 p-1 rounded-lg transition-all border border-transparent ${
              canForceStart
                ? 'text-muted-foreground/70 hover:text-orange-500 hover:bg-orange-500/10 hover:border-orange-500/25'
                : 'opacity-0 pointer-events-none'
            }`}
          >
            <Play className="w-4.5 h-4.5 text-orange-500" />
          </button>
        )}

        {onRequeue && (
          <button
            onClick={() => onRequeue(item.item_id)}
            disabled={!canRequeue}
            title={canRequeue ? "Requeue generation" : "Cannot requeue this item"}
            className={`flex-shrink-0 p-1 rounded-lg transition-all border border-transparent ${
              canRequeue
                ? 'text-muted-foreground/70 hover:text-blue-500 hover:bg-blue-500/10 hover:border-blue-500/25'
                : 'opacity-0 pointer-events-none'
            }`}
          >
            <RotateCw className="w-4.5 h-4.5" />
          </button>
        )}

        {/* Thumbnail (if available) */}
        {item.shot_index && item.project_id && (
          <div
            className="flex-shrink-0 w-12 h-12 rounded-lg bg-muted overflow-hidden cursor-pointer hover:ring-2 hover:ring-primary transition-all bg-black/20"
            onClick={() => onImageClick?.(item.item_id)}
            title="View Fullscreen"
          >
            <img
              src={getImageUrl() || ''}
              alt={`Shot ${item.shot_index}`}
              className="w-full h-full object-cover"
              onError={(e) => {
                (e.target as HTMLImageElement).style.display = 'none';
              }}
            />
          </div>
        )}

        {/* Content */}
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-0.5 min-w-0">
            {/* Shot number — the identity of the item */}
            {item.shot_index && (
              <span className="text-sm font-semibold text-foreground tabular-nums shrink-0">
                Shot {item.shot_index}
              </span>
            )}

            {/* Generation type badge */}
            <span className={`px-1.5 py-px rounded border text-[10px] font-medium shrink-0 ${getGenerationTypeColor()}`}>
              {getGenerationTypeLabel()}
            </span>

            {/* FLFI2V badge */}
            {item.is_flfi2v && (
              <span className="px-1.5 py-px rounded border text-[10px] font-medium bg-pink-500/10 text-pink-300 border-pink-500/25 shrink-0">
                FLFI2V
              </span>
            )}

            {/* Project title — muted, truncates; the shot is the identity */}
            <span
              className="text-xs text-muted-foreground truncate min-w-0"
              title={item.project_title || item.project_id}
            >
              {item.project_title || item.project_id}
            </span>
          </div>

          {/* Scene and character info */}
          {(item.scene_name || item.character_name) && (
            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground/80 mb-0.5">
              {item.scene_name && <span className="truncate">{item.scene_name}</span>}
              {item.character_name && <span className="truncate">· {item.character_name}</span>}
            </div>
          )}

          {/* Compact time meta — full dates on hover */}
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[10px] text-muted-foreground/70 tabular-nums">
            {created && (
              <span title={`Created: ${formatFullDate(item.created_at)}`}>
                created {created}
              </span>
            )}
            {started && (
              <span title={`Started: ${formatFullDate(item.started_at)}`}>
                started {started}
              </span>
            )}
            {ended && (
              <span title={`Ended: ${formatFullDate(item.completed_at)}`}>
                ended {ended}
              </span>
            )}
            {duration && (
              <span className="text-blue-400 font-medium" title="Total generation time">
                {duration}
              </span>
            )}
          </div>

          {/* Error message */}
          {item.status === QueueItemStatus.FAILED && item.error_message && (
            <div className="mt-1.5 text-xs text-red-400 bg-red-500/10 border border-red-500/20 px-2 py-1 rounded-md font-medium">
              {item.error_message}
            </div>
          )}

          {/* Progress bar (for active items) */}
          {item.status === QueueItemStatus.ACTIVE && (
            <div className="mt-1.5">
              <div className="flex items-center justify-between text-[10px] text-muted-foreground mb-0.5">
                <span className="text-blue-400 font-medium" title={comfyServerName ? `Rendering on ComfyUI server "${comfyServerName}"` : undefined}>
                  Generating…{comfyServerName ? ` on ${comfyServerName}` : ''}
                </span>
                <span className="tabular-nums">{item.progress}%</span>
              </div>
              <div className="w-full bg-muted rounded-full h-1">
                <div
                  className="bg-blue-500 h-1 rounded-full transition-all duration-300"
                  style={{ width: `${item.progress}%` }}
                />
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default QueueItem;
