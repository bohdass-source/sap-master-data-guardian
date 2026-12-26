"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import type { AIStatus, PrioritiesOut } from "@/types/api";

export function useAIStatus() {
  return useQuery({
    queryKey: [KEYS.aiStatus],
    queryFn: ({ signal }) => api.get<AIStatus>("/ai/status", undefined, signal),
  });
}

export function usePriorities(runId: string) {
  return useQuery({
    queryKey: [KEYS.priorities, runId],
    queryFn: ({ signal }) => api.get<PrioritiesOut>("/ai/priorities", { run_id: runId }, signal),
  });
}
