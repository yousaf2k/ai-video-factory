/**
 * useLLMLogs hook - LLM call log list + per-entry detail for the Logs page
 */
import { keepPreviousData, useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import { toast } from 'sonner';

const LIST_KEY_BASE = ['llm-logs'];

export interface LLMLogsFilter {
  status?: string; // 'success' | 'error' | undefined (all)
  provider?: string; // provider name or undefined (all)
}

export function useLLMLogs(
  options: {
    refetchIntervalMs?: number;
    order?: 'asc' | 'desc';
    status?: string | null;
    provider?: string | null;
  } = {}
) {
  const queryClient = useQueryClient();
  const order = options.order ?? 'desc';
  const status = options.status ?? null;
  const provider = options.provider ?? null;

  const listQuery = useQuery({
    queryKey: [...LIST_KEY_BASE, order, status, provider],
    queryFn: () => api.listLLMLogs(500, order, status ?? undefined, provider ?? undefined),
    refetchInterval: options.refetchIntervalMs ?? 10000,
    placeholderData: keepPreviousData, // keep the list visible while the other order loads
  });

  const clearMutation = useMutation({
    mutationFn: () => api.clearLLMLogs(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: LIST_KEY_BASE });
      toast.success('LLM call log cleared');
    },
    onError: () => {
      toast.error('Failed to clear LLM call log');
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (ids: string[]) => api.deleteLLMLogs(ids),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: LIST_KEY_BASE });
      toast.success(
        res.deleted === 1 ? 'Deleted 1 log entry' : `Deleted ${res.deleted} log entries`
      );
    },
    onError: () => {
      toast.error('Failed to delete log entries');
    },
  });

  const deleteLogMutation = useMutation({
    mutationFn: (id: string) => api.deleteLLMLog(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: LIST_KEY_BASE });
      toast.success('Log entry deleted');
    },
    onError: () => {
      toast.error('Failed to delete log entry');
    },
  });

  return {
    entries: listQuery.data?.entries ?? [],
    total: listQuery.data?.total ?? 0,
    isLoading: listQuery.isLoading,
    error: listQuery.error as Error | null,
    refetch: listQuery.refetch,
    clearLogs: clearMutation.mutate,
    isClearing: clearMutation.isPending,
    deleteLogs: deleteMutation.mutate,
    isDeleting: deleteMutation.isPending,
    deleteLog: deleteLogMutation.mutate,
    isDeletingLog: deleteLogMutation.isPending,
  };
}

export function useLLMLogDetail(entryId: string | null) {
  return useQuery({
    queryKey: ['llm-logs', 'detail', entryId],
    queryFn: () => api.getLLMLog(entryId!),
    enabled: !!entryId,
  });
}
