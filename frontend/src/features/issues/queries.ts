"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Query } from "@/lib/api-client";
import { KEYS, RESULT_KEYS, useApiMutation } from "@/lib/api-hooks";
import type { IssueDetail, IssueOut, Page, ProposalOut, RuleOut } from "@/types/api";

export function useIssues(filter: Query, enabled = true) {
  return useQuery({
    queryKey: [KEYS.issues, "list", filter],
    queryFn: ({ signal }) => api.get<Page<IssueOut>>("/quality/issues", filter, signal),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useIssueDetail(id: string) {
  return useQuery({
    queryKey: [KEYS.issues, "detail", id],
    queryFn: ({ signal }) => api.get<IssueDetail>(`/quality/issues/${id}`, undefined, signal),
  });
}

/** Proposals with and without a finding. The key belongs to the issues, so every decision refreshes it. */
export function useProposals(filter: Query, enabled = true) {
  return useQuery({
    queryKey: [KEYS.issues, "proposals", filter],
    queryFn: ({ signal }) => api.get<Page<ProposalOut>>("/quality/proposals", filter, signal),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useRules() {
  return useQuery({
    queryKey: [KEYS.rules, "list"],
    queryFn: ({ signal }) => api.get<RuleOut[]>("/rules", undefined, signal),
  });
}

/** Shared by all changes of an issue: the API answers with the new state. */
export function useIssueMutation<TVariables = void>(
  issueId: string,
  mutationFn: (variables: TVariables) => Promise<IssueDetail>,
  success: string,
  onDone?: () => void,
) {
  const client = useQueryClient();
  return useApiMutation({
    mutationFn,
    invalidates: RESULT_KEYS,
    success,
    onSuccess: (issue) => {
      client.setQueryData([KEYS.issues, "detail", issueId], issue);
      onDone?.();
    },
  });
}
