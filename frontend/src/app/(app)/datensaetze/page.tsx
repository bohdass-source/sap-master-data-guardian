import type { Metadata } from "next";
import { CurrentRecords } from "@/features/records/current-records";

export const metadata: Metadata = { title: "Datensätze" };

export default function CurrentRecordsPage() {
  return <CurrentRecords />;
}
