"use client";

import { useId } from "react";
import { Select } from "@/components/ui/field";
import { useDatasetSelection } from "@/features/datasets/dataset-context";

export function DatasetSwitcher() {
  const id = useId();
  const { datasets, current, loading, select } = useDatasetSelection();
  if (!current) {
    return <p className="text-ink-soft">{loading ? "Datenbestände werden geladen" : "Kein Datenbestand vorhanden"}</p>;
  }
  return (
    <div className="flex min-w-0 flex-1 items-center gap-2 sm:max-w-md">
      <label htmlFor={id} className="sr-only text-ink-soft sm:not-sr-only">
        Datenbestand
      </label>
      <Select id={id} value={current.id} onChange={(event) => select(event.target.value)} className="font-medium">
        {datasets.map((dataset) => (
          <option key={dataset.id} value={dataset.id}>
            {dataset.latest_snapshot ? dataset.name : `${dataset.name} (leer)`}
          </option>
        ))}
      </Select>
    </div>
  );
}
