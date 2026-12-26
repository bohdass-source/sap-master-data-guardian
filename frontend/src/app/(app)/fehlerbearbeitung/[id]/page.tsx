import type { Metadata } from "next";
import { IssueDetailView } from "@/features/issues/issue-detail-view";

export const metadata: Metadata = { title: "Befund" };

export default async function IssuePage({ params }: PageProps<"/fehlerbearbeitung/[id]">) {
  const { id } = await params;
  return <IssueDetailView key={id} id={id} />;
}
