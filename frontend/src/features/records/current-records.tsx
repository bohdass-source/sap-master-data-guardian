"use client";

import { DatasetGate } from "@/features/datasets/dataset-gate";
import { RecordExplorer } from "@/features/records/record-explorer";

/** /datensaetze without an id shows the selected data set. */
export function CurrentRecords() {
  return <DatasetGate title="Datensätze">{(dataset) => <RecordExplorer key={dataset.id} datasetId={dataset.id} />}</DatasetGate>;
}
