"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import type { MappingProfileOut, ReadinessOverview } from "@/types/api";

export function useReadiness(datasetId: string) {
  return useQuery({
    queryKey: [KEYS.readiness, datasetId],
    queryFn: ({ signal }) =>
      api.get<ReadinessOverview>("/migration/readiness", { dataset_id: datasetId }, signal),
  });
}

export function useMappings() {
  return useQuery({
    queryKey: [KEYS.mappings],
    queryFn: ({ signal }) => api.get<MappingProfileOut[]>("/migration/mappings", undefined, signal),
  });
}
