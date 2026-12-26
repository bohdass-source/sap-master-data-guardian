import type { Metadata } from "next";
import { DuplicateReviewView } from "@/features/duplicates/duplicate-review-view";

export const metadata: Metadata = { title: "Dublettenprüfung" };

export default function DuplicatesPage() {
  return <DuplicateReviewView />;
}
