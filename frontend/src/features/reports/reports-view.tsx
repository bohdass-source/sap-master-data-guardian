"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download, FileText, Trash2 } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { EmptyState, ErrorNotice } from "@/components/ui/states";
import { DataTable, Pagination, Td, Th } from "@/components/ui/table";
import { DatasetGate } from "@/features/datasets/dataset-gate";
import { ReportForm } from "@/features/reports/report-form";
import { useCan, useSession } from "@/features/session/session";
import { api, downloadFile } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { formatBytes, formatDateTime } from "@/lib/format";
import { REPORT_FORMAT_LABELS, REPORT_TYPE_LABELS } from "@/lib/labels";
import { pageFrom, useUrlState } from "@/lib/url-state";
import type { DatasetOut, Page, ReportOut } from "@/types/api";

export function ReportsView() {
  return (
    <DatasetGate title="Berichte">{(dataset) => <ReportsContent key={dataset.id} dataset={dataset} />}</DatasetGate>
  );
}

function ReportsContent({ dataset }: { dataset: DatasetOut }) {
  const can = useCan();
  return (
    <>
      <PageHeader
        title="Berichte"
        description="Ergebnisse und Daten zum Weitergeben. Exporte sind keine zertifizierten Migrationsvorlagen von SAP."
      />
      <div className="space-y-6">
        {can("report:generate") && <ReportForm dataset={dataset} />}
        <ReportList dataset={dataset} />
      </div>
    </>
  );
}

function ReportList({ dataset }: { dataset: DatasetOut }) {
  const can = useCan();
  const me = useSession();
  const { get, update } = useUrlState();
  const page = pageFrom(get("seite"));
  const [deleting, setDeleting] = useState<ReportOut | null>(null);
  const reports = useQuery({
    queryKey: [KEYS.reports, dataset.id, page],
    queryFn: ({ signal }) =>
      api.get<Page<ReportOut>>("/reports", { dataset_id: dataset.id, page, page_size: 20 }, signal),
    placeholderData: keepPreviousData,
  });
  const download = useApiMutation({
    mutationFn: (report: ReportOut) => downloadFile(`/reports/${report.id}/download`, report.filename),
    success: (name) => `„${name}“ wurde heruntergeladen.`,
  });
  const remove = useApiMutation({
    mutationFn: (report: ReportOut) => api.delete(`/reports/${report.id}`),
    invalidates: [KEYS.reports],
    success: "Der Bericht wurde gelöscht.",
    onSuccess: () => setDeleting(null),
  });
  const mayDelete = (report: ReportOut) =>
    can("report:generate") && (report.created_by.id === me.id || can("user:manage"));

  return (
    <Panel title="Erstellte Berichte" description={`Berichte zu „${dataset.name}“`} flush>
      {download.error && <ErrorNotice error={download.error} className="m-4 mt-0" />}
      <QueryView query={reports}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState icon={FileText} title="Noch keine Berichte">
              {can("report:generate")
                ? "Wählen Sie oben Berichtsart und Format und erstellen Sie den ersten Bericht."
                : "Zu diesem Datenbestand wurde noch kein Bericht erstellt."}
            </EmptyState>
          ) : (
            <>
              <DataTable
                label="Erstellte Berichte"
                head={
                  <>
                    <Th>Bericht</Th>
                    <Th>Version</Th>
                    <Th>Format</Th>
                    <Th numeric>Größe</Th>
                    <Th>Erstellt</Th>
                    <Th>Aktionen</Th>
                  </>
                }
              >
                {data.items.map((report) => (
                  <tr key={report.id}>
                    <Td className="min-w-60">
                      <span className="font-medium">{REPORT_TYPE_LABELS[report.report_type]}</span>
                      {report.parameters.include_pii === true && (
                        <span className="ml-2">
                          <Badge tone="high">Enthält personenbezogene Daten</Badge>
                        </span>
                      )}
                      <span className="block text-xs text-ink-soft wrap-anywhere">{report.filename}</span>
                      <span className="block max-w-80 truncate font-mono text-xs text-ink-soft" title={report.sha256}>
                        SHA-256 {report.sha256}
                      </span>
                    </Td>
                    <Td>{report.snapshot_version}</Td>
                    <Td className="whitespace-nowrap">{REPORT_FORMAT_LABELS[report.report_format]}</Td>
                    <Td numeric>{formatBytes(report.size_bytes)}</Td>
                    <Td className="whitespace-nowrap">
                      {formatDateTime(report.created_at)}
                      <span className="block text-xs text-ink-soft">{report.created_by.display_name}</span>
                    </Td>
                    <Td>
                      <span className="flex gap-2">
                        {report.parameters.include_pii === true && !can("pii:read") ? (
                          <span className="max-w-52 text-xs text-ink-soft">
                            Ihre Rolle darf diesen Bericht nicht herunterladen.
                          </span>
                        ) : (
                          <Button
                            size="sm"
                            icon={Download}
                            aria-label={`${report.filename} herunterladen`}
                            pending={download.isPending && download.variables.id === report.id}
                            onClick={() => download.mutate(report)}
                          >
                            Herunterladen
                          </Button>
                        )}
                        {mayDelete(report) && (
                          <Button
                            size="sm"
                            variant="ghost"
                            icon={Trash2}
                            aria-label={`${report.filename} löschen`}
                            onClick={() => {
                              remove.reset();
                              setDeleting(report);
                            }}
                          />
                        )}
                      </span>
                    </Td>
                  </tr>
                ))}
              </DataTable>
              <Pagination
                label="Berichte"
                page={data.page}
                pageSize={data.page_size}
                total={data.total}
                onPage={(next) => update({ seite: next === 1 ? null : String(next) })}
              />
            </>
          )
        }
      </QueryView>
      <ConfirmDialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        title="Bericht löschen"
        confirmLabel="Bericht löschen"
        danger
        pending={remove.isPending}
        error={remove.error}
        onConfirm={() => deleting && remove.mutate(deleting)}
      >
        <p>„{deleting?.filename}“ wird dauerhaft entfernt. Die zugrunde liegenden Daten bleiben erhalten.</p>
      </ConfirmDialog>
    </Panel>
  );
}
