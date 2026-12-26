import type { Metadata } from "next";
import { ReadinessView } from "@/features/readiness/readiness-view";

export const metadata: Metadata = { title: "Migrationsbereitschaft" };

export default function ReadinessPage() {
  return <ReadinessView />;
}
