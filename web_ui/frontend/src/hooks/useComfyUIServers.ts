/**
 * React hooks for the ComfyUI server pool — the ComfyUI instances the
 * generation queue routes to (Configuration page, queue item labels).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/services/api';
import type { ComfyUIServer, ComfyUIServerFields } from '@/types';

const serversKey = ['comfyui-servers'] as const;
const statusKey = ['comfyui-servers', 'status'] as const;

/** Saved server configuration (fast, no network beyond the backend) */
export function useComfyUIServers() {
  return useQuery({
    queryKey: serversKey,
    queryFn: () => api.getComfyUIServers(),
    staleTime: 15_000,
  });
}

/** Live health of every server: online flag, GPU, queue depth. Each call
 * probes every server, so only poll while the list is on screen. */
export function useComfyUIServersStatus({ poll = true }: { poll?: boolean } = {}) {
  return useQuery({
    queryKey: statusKey,
    queryFn: () => api.getComfyUIServersStatus(),
    refetchInterval: poll ? 15_000 : false,
    staleTime: 5_000,
  });
}

function useInvalidateServers() {
  const queryClient = useQueryClient();
  return () => {
    queryClient.invalidateQueries({ queryKey: serversKey });
    queryClient.invalidateQueries({ queryKey: ['config'] });
  };
}

export function useAddComfyUIServer() {
  const invalidate = useInvalidateServers();
  return useMutation({
    mutationFn: (fields: ComfyUIServerFields) => api.addComfyUIServer(fields),
    onSuccess: invalidate,
  });
}

export function useUpdateComfyUIServer() {
  const invalidate = useInvalidateServers();
  return useMutation({
    mutationFn: ({ serverId, fields }: { serverId: string; fields: ComfyUIServerFields }) =>
      api.updateComfyUIServer(serverId, fields),
    onSuccess: invalidate,
  });
}

export function useDeleteComfyUIServer() {
  const invalidate = useInvalidateServers();
  return useMutation({
    mutationFn: (serverId: string) => api.deleteComfyUIServer(serverId),
    onSuccess: invalidate,
  });
}

/** Display name of the ComfyUI server a queue item runs on ("" for other engines) */
export function useComfyUIServerName(serverId?: string | null): string {
  const { data } = useComfyUIServers();
  if (!serverId) return '';
  const server: ComfyUIServer | undefined = data?.servers.find((s) => s.id === serverId);
  return server?.name ?? serverId;
}
