"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createContext, type ReactNode, useContext, useEffect, useSyncExternalStore } from "react";
import { useDatasetList } from "@/features/datasets/queries";
import type { ApiError } from "@/lib/api-client";
import type { DatasetOut } from "@/types/api";

const STORAGE_KEY = "guardian.dataset";
const CHANGE_EVENT = "guardian:dataset";
const DATASET_PARAM = "datenbestand";

function subscribe(onChange: () => void): () => void {
  window.addEventListener(CHANGE_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(CHANGE_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** Remembers the data set for all pages of this browser. Only the id is stored. */
export function rememberDataset(id: string): void {
  if (window.localStorage.getItem(STORAGE_KEY) === id) return;
  window.localStorage.setItem(STORAGE_KEY, id);
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

interface DatasetSelection {
  datasets: DatasetOut[];
  current: DatasetOut | null;
  /** The address names a data set that does not exist (any more) or is not shared with this person. */
  missing: boolean;
  loading: boolean;
  error: ApiError | null;
  select: (id: string) => void;
}

const DatasetContext = createContext<DatasetSelection | null>(null);

export function useDatasetSelection(): DatasetSelection {
  const selection = useContext(DatasetContext);
  if (!selection) throw new Error("useDatasetSelection needs a DatasetProvider");
  return selection;
}

/** Without a choice, start with a data set that already has results. */
function defaultDataset(datasets: DatasetOut[]): DatasetOut | null {
  return datasets.find((item) => item.latest_snapshot?.latest_run_id) ?? datasets[0] ?? null;
}

export function DatasetProvider({ children }: { children: ReactNode }) {
  const list = useDatasetList();
  const router = useRouter();
  const pathname = usePathname();
  const requested = useSearchParams().get(DATASET_PARAM);
  const stored = useSyncExternalStore(
    subscribe,
    () => window.localStorage.getItem(STORAGE_KEY),
    () => null,
  );

  const datasets = list.data?.items ?? [];
  const found = datasets.find((item) => item.id === (requested ?? stored));
  // Never replace a requested data set silently: people would work on the wrong data.
  const unknown = requested !== null && !found;
  const current = found ?? (unknown ? null : defaultDataset(datasets));
  const remembered = requested && found ? found.id : null;

  useEffect(() => {
    if (remembered) rememberDataset(remembered);
  }, [remembered]);

  function select(id: string) {
    // Filters, selected runs and detail pages belong to the previous data set. The new one is part of the
    // address, so that both change in the same moment.
    const [, section = ""] = pathname.split("/");
    router.push(section === "datensaetze" ? `/datensaetze/${id}` : `/${section}?${DATASET_PARAM}=${id}`);
  }

  return (
    <DatasetContext
      value={{
        datasets,
        current,
        missing: unknown && list.isSuccess && !list.isFetching,
        loading: list.isPending || (unknown && list.isFetching),
        error: list.isPending ? null : list.error,
        select,
      }}
    >
      {children}
    </DatasetContext>
  );
}
