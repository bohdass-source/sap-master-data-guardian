import type { ReactNode } from "react";
import { AppShell } from "@/components/layout/app-shell";
import { DatasetProvider } from "@/features/datasets/dataset-context";
import { SessionProvider } from "@/features/session/session";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <DatasetProvider>
        <AppShell>{children}</AppShell>
      </DatasetProvider>
    </SessionProvider>
  );
}
