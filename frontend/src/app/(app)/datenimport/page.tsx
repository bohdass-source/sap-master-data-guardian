import type { Metadata } from "next";
import { ImportPage } from "@/features/imports/import-page";

export const metadata: Metadata = { title: "Datenimport" };

export default function DataImportPage() {
  return <ImportPage />;
}
