import type { Metadata } from "next";
import { Overview } from "@/features/overview/overview";

export const metadata: Metadata = { title: "Übersicht" };

export default function OverviewPage() {
  return <Overview />;
}
