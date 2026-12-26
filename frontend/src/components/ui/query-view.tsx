"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ErrorNotice, Skeleton } from "@/components/ui/states";
import type { ApiError } from "@/lib/api-client";

interface QueryViewProps<T> {
  query: UseQueryResult<T, ApiError>;
  rows?: number;
  children: (data: T) => ReactNode;
}

/** Loading, error and data state of a query. Already loaded data stays visible when a refresh fails. */
export function QueryView<T>({ query, rows, children }: QueryViewProps<T>) {
  const { data, error, isPlaceholderData, refetch } = query;
  if (data === undefined) {
    return error ? (
      <ErrorNotice error={error} onRetry={() => void refetch()} className="m-4" />
    ) : (
      <Skeleton rows={rows} />
    );
  }
  return (
    <>
      {error && <ErrorNotice error={error} onRetry={() => void refetch()} className="m-4" />}
      <div
        aria-busy={isPlaceholderData}
        className={isPlaceholderData ? "opacity-60 transition-opacity duration-300" : undefined}
      >
        {children(data)}
      </div>
    </>
  );
}
