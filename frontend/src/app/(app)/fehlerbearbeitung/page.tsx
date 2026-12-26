import type { Metadata } from "next";
import { WorkQueue } from "@/features/issues/work-queue";

export const metadata: Metadata = { title: "Fehlerbearbeitung" };

export default function WorkQueuePage() {
  return <WorkQueue />;
}
