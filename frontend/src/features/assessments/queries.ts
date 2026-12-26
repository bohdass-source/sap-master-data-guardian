"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "@/lib/api-client";
import { invalidate, KEYS, RESULT_KEYS } from "@/lib/api-hooks";
import type { AssessmentDetail, AssessmentOut, Page, ProfileOut, RunStatus } from "@/types/api";

const POLL_MS = 2_000;
const DERIVED_KEYS = RESULT_KEYS.filter((key) => key !== KEYS.assessments);

export function isActive(status: RunStatus): boolean {
  return status === "queued" || status === "running";
}

/** Latest runs of a data set. Polls while one is queued or running and refreshes all results when it ends. */
export function useRuns(datasetId: string) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: [KEYS.assessments, "list", datasetId],
    queryFn: ({ signal }) =>
      api.get<Page<AssessmentOut>>("/assessments", { dataset_id: datasetId, page_size: 50 }, signal),
    refetchInterval: ({ state }) => (state.data?.items.some((run) => isActive(run.status)) ? POLL_MS : false),
  });

  const active = query.data?.items.some((run) => isActive(run.status)) ?? false;
  const wasActive = useRef(false);
  useEffect(() => {
    if (wasActive.current && !active) void invalidate(client, DERIVED_KEYS);
    wasActive.current = active;
  }, [active, client]);

  return query;
}

export function useRunDetail(runId: string | null) {
  return useQuery({
    queryKey: [KEYS.assessments, "detail", runId],
    queryFn: ({ signal }) => api.get<AssessmentDetail>(`/assessments/${runId}`, undefined, signal),
    enabled: runId !== null,
  });
}

export function useProfiles() {
  return useQuery({
    queryKey: [KEYS.profiles],
    queryFn: ({ signal }) => api.get<ProfileOut[]>("/profiles", undefined, signal),
  });
}
