"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import type { ImportJobOut, ImportSourceInfo, ImportStatus, Page, RowStatus, SourceRowOut } from "@/types/api";

export function useImports(filter: { status: ImportStatus | ""; page: number }) {
  return useQuery({
    queryKey: [KEYS.imports, "list", filter],
    queryFn: ({ signal }) => api.get<Page<ImportJobOut>>("/imports", { ...filter, page_size: 10 }, signal),
    placeholderData: keepPreviousData,
  });
}

export function useImport(id: string) {
  return useQuery({
    queryKey: [KEYS.imports, "detail", id],
    queryFn: ({ signal }) => api.get<ImportJobOut>(`/imports/${id}`, undefined, signal),
  });
}

export function useImportRows(importId: string, fileId: string, status: RowStatus | "", page: number) {
  return useQuery({
    queryKey: [KEYS.imports, "rows", importId, fileId, status, page],
    queryFn: ({ signal }) =>
      api.get<Page<SourceRowOut>>(
        `/imports/${importId}/files/${fileId}/rows`,
        { status, page, page_size: 25 },
        signal,
      ),
    placeholderData: keepPreviousData,
  });
}

export function useImportSources() {
  return useQuery({
    queryKey: [KEYS.importSources],
    queryFn: ({ signal }) => api.get<ImportSourceInfo[]>("/imports/sources", undefined, signal),
  });
}
