"use client";

import {
  type QueryClient,
  type QueryKey,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useToast } from "@/components/ui/toast";
import type { ApiError } from "@/lib/api-client";

declare module "@tanstack/react-query" {
  interface Register {
    defaultError: ApiError;
  }
}

/** First elements of all query keys, used to refresh everything a change can affect. */
export const KEYS = {
  session: "session",
  catalog: "catalog",
  directory: "directory",
  users: "users",
  datasets: "datasets",
  records: "records",
  importSources: "import-sources",
  imports: "imports",
  assessments: "assessments",
  dashboard: "dashboard",
  readiness: "readiness",
  issues: "issues",
  duplicates: "duplicates",
  rules: "rules",
  profiles: "profiles",
  mappings: "mappings",
  reports: "reports",
  aiStatus: "ai-status",
  priorities: "priorities",
  audit: "audit",
} as const;

type KeyRoot = (typeof KEYS)[keyof typeof KEYS];

/** Everything derived from an assessment and the decisions on its findings. */
export const RESULT_KEYS: readonly KeyRoot[] = [
  KEYS.assessments,
  KEYS.dashboard,
  KEYS.readiness,
  KEYS.issues,
  KEYS.duplicates,
  KEYS.datasets,
  KEYS.priorities,
];

export function invalidate(client: QueryClient, roots: readonly KeyRoot[]): Promise<void[]> {
  return Promise.all(roots.map((root) => client.invalidateQueries({ queryKey: [root] satisfies QueryKey })));
}

interface ApiMutationOptions<TData, TVariables> {
  mutationFn: (variables: TVariables) => Promise<TData>;
  invalidates?: readonly KeyRoot[];
  success?: string | ((data: TData, variables: TVariables) => string);
  onSuccess?: (data: TData, variables: TVariables) => void;
}

/** Mutation that refreshes affected views, also after a conflict, because the shown state was outdated then. */
export function useApiMutation<TData, TVariables = void>(options: ApiMutationOptions<TData, TVariables>) {
  const client = useQueryClient();
  const notify = useToast();
  const { mutationFn, invalidates = [], success, onSuccess } = options;

  return useMutation<TData, ApiError, TVariables>({
    mutationFn,
    onSuccess: (data, variables) => {
      void invalidate(client, invalidates);
      if (success) notify(typeof success === "string" ? success : success(data, variables));
      onSuccess?.(data, variables);
    },
    onError: (error) => {
      if (error.status === 409) void invalidate(client, invalidates);
    },
  });
}
