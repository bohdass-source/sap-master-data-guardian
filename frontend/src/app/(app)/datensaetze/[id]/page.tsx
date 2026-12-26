import type { Metadata } from "next";
import { RecordExplorer } from "@/features/records/record-explorer";

export const metadata: Metadata = { title: "Datensätze" };

export default async function RecordsPage({ params }: PageProps<"/datensaetze/[id]">) {
  const { id } = await params;
  return <RecordExplorer key={id} datasetId={id} />;
}
