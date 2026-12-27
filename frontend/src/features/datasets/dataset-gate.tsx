"use client";

import { Database } from "lucide-react";
import type { ReactNode } from "react";
import { LinkButton } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/panel";
import { EmptyState, ErrorNotice, Skeleton } from "@/components/ui/states";
import { useDatasetSelection } from "@/features/datasets/dataset-context";
import { useCan } from "@/features/session/session";
import type { DatasetOut } from "@/types/api";

interface DatasetGateProps {
  /** Heading of the page while there is no data set; with one the page renders its own header. */
  title?: string;
  children: (dataset: DatasetOut) => ReactNode;
}

/** Renders a page only when a data set is selected; otherwise explains how to get one. */
export function DatasetGate({ title, children }: DatasetGateProps) {
  const { current } = useDatasetSelection();
  if (current) return children(current);
  return (
    <>
      {title && <PageHeader title={title} />}
      <NoDataset />
    </>
  );
}

function NoDataset() {
  const { missing, loading, error } = useDatasetSelection();
  const can = useCan();
  if (loading) return <Skeleton rows={6} />;
  if (error) return <ErrorNotice error={error} />;
  if (missing) {
    return (
      <div className="rounded-lg border border-line bg-surface">
        <EmptyState
          icon={Database}
          title="Dieser Datenbestand ist nicht verfügbar"
          actions={<LinkButton href="/">Zur Übersicht</LinkButton>}
        >
          Er wurde gelöscht oder ist für Ihr Konto nicht freigegeben. Oben können Sie einen anderen Datenbestand wählen.
        </EmptyState>
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-line bg-surface">
      <EmptyState
        icon={Database}
        title="Noch kein Datenbestand vorhanden"
        actions={
          can("dataset:import") && (
            <LinkButton href="/datenimport" variant="primary">
              Daten importieren
            </LinkButton>
          )
        }
      >
        {can("dataset:import")
          ? "Laden Sie Dateien hoch oder verwenden Sie die synthetischen Beispieldaten."
          : "Für Ihr Konto ist noch kein Datenbestand freigegeben. Bitten Sie die verantwortliche Person um Zugriff."}
      </EmptyState>
    </div>
  );
}
