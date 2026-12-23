/**
 * React hooks for story management: the combined generate call plus the two
 * story stages (master script -> scenes).
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/services/api';
import type { Story, UpdateStoryRequest } from '@/types';

// Hook to update story
export function useUpdateStory(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (story: Story) => {
      const request: UpdateStoryRequest = { story };
      return api.updateStory(projectId, request);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Hook to generate story (both passes in one call)
export function useGenerateStory(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (director: string = 'default') => api.generateStory(projectId, director),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Stage 1: generate the master script from the project's idea
export function useGenerateMasterScript(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (director?: string) => api.generateMasterScript(projectId, director),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Edit the saved master script text
export function useUpdateMasterScript(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (masterScript: string) => api.updateMasterScript(projectId, masterScript),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}

// Stage 2: break the saved master script into scenes
export function useGenerateScenes(projectId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (director?: string) => api.generateScenes(projectId, director),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['project', projectId] });
    },
  });
}