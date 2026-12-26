"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import type { CatalogEntity, DatasetDetail, DatasetOut, EntityType, Page, UserRef } from "@/types/api";

const MAX_PAGE_SIZE = 200;

export function useDatasetList() {
  return useQuery({
    queryKey: [KEYS.datasets, "list"],
    queryFn: ({ signal }) => api.get<Page<DatasetOut>>("/datasets", { page_size: MAX_PAGE_SIZE }, signal),
  });
}

export function useDatasetDetail(id: string | null, options?: { staleTime: number }) {
  return useQuery({
    ...options,
    queryKey: [KEYS.datasets, "detail", id],
    queryFn: ({ signal }) => api.get<DatasetDetail>(`/datasets/${id}`, undefined, signal),
    enabled: id !== null,
  });
}

export function useDirectory(enabled = true) {
  return useQuery({
    queryKey: [KEYS.directory],
    queryFn: ({ signal }) => api.get<UserRef[]>("/users/directory", undefined, signal),
    enabled,
    staleTime: 5 * 60_000,
  });
}

export function useCatalog() {
  return useQuery({
    queryKey: [KEYS.catalog],
    queryFn: ({ signal }) => api.get<CatalogEntity[]>("/catalog", undefined, signal),
    staleTime: Infinity,
  });
}

/** German field labels from the catalogue. Until it is loaded, a neutral text avoids raw field names. */
export function useFieldLabel(): (entityType: EntityType, field: string) => string {
  const { data } = useCatalog();
  return (entityType, field) => {
    if (!data) return "Feld wird geladen";
    const entity = data.find((item) => item.type === entityType);
    return entity?.fields.find((item) => item.name === field)?.label ?? field;
  };
}
