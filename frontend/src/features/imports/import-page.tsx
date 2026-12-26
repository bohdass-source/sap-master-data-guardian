"use client";

import { Inbox, Info } from "lucide-react";
import Link from "next/link";
import { ImportStatusBadge } from "@/components/ui/badge";
import { TEXT_LINK } from "@/components/ui/button";
import { PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { EmptyState, Notice } from "@/components/ui/states";
import { DataTable, Pagination, Td, Th } from "@/components/ui/table";
import { ImportReview } from "@/features/imports/import-review";
import { ImportStart } from "@/features/imports/import-start";
import { useImports } from "@/features/imports/queries";
import { FilterSelect } from "@/features/issues/issue-list";
import { useCan } from "@/features/session/session";
import { formatCount, formatDateTime } from "@/lib/format";
import { IMPORT_SOURCE_LABELS, IMPORT_STATUS_LABELS } from "@/lib/labels";
import { oneOf, pageFrom, useUrlState } from "@/lib/url-state";
import type { ImportStatus } from "@/types/api";

const STATUSES: readonly ImportStatus[] = ["staged", "invalid", "committed", "discarded"];

export function ImportPage() {
  const { get, update } = useUrlState();
  const can = useCan();
  const importId = get("import");

  if (importId) return <ImportReview key={importId} importId={importId} />;
  return (
    <>
      <PageHeader
        title="Datenimport"
        description="Dateien werden zuerst geprüft. Erst mit Ihrer Freigabe entsteht eine neue Version im Datenbestand."
      />
      <div className="space-y-6">
        {can("dataset:import") ? (
          <ImportStart onStaged={(job) => update({ import: job.id }, "push")} />
        ) : (
          <Notice title="Ihre Rolle kann keine Daten importieren">Sie können die bisherigen Importe ansehen.</Notice>
        )}
        <ImportHistory />
      </div>
    </>
  );
}

function ImportHistory() {
  const { get, update } = useUrlState();
  const status = oneOf(get("status"), STATUSES);
  const imports = useImports({ status, page: pageFrom(get("seite")) });
  return (
    <Panel
      title="Importverlauf"
      flush
      actions={
        <div className="w-52">
          <FilterSelect
            label="Status"
            value={status}
            onChange={(value) => update({ status: value, seite: null })}
            options={[["", "Alle"], ...STATUSES.map((item) => [item, IMPORT_STATUS_LABELS[item]] as const)]}
          />
        </div>
      }
    >
      <QueryView query={imports}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState icon={status ? Info : Inbox} title="Keine Importe gefunden">
              {status ? "Zu diesem Status gibt es keinen Import." : "Der erste Import erscheint hier mit allen Kennzahlen."}
            </EmptyState>
          ) : (
            <>
              <DataTable
                label="Importverlauf"
                head={
                  <>
                    <Th>Import</Th>
                    <Th>Datenbestand</Th>
                    <Th>Status</Th>
                    <Th numeric>Dateien</Th>
                    <Th numeric>Zeilen</Th>
                    <Th numeric>Gültig</Th>
                    <Th numeric>Abgelehnt</Th>
                    <Th>Erstellt von</Th>
                  </>
                }
              >
                {data.items.map((job) => (
                  <tr key={job.id}>
                    <Td className="whitespace-nowrap">
                      <Link href={`/datenimport?import=${job.id}`} className={TEXT_LINK}>
                        {formatDateTime(job.created_at)}
                      </Link>
                      <span className="block text-xs text-ink-soft">{IMPORT_SOURCE_LABELS[job.source]}</span>
                    </Td>
                    <Td className="min-w-40">
                      {job.dataset_name}
                      {job.snapshot_version !== null && (
                        <span className="block text-xs text-ink-soft">Version {job.snapshot_version}</span>
                      )}
                    </Td>
                    <Td>
                      <ImportStatusBadge value={job.status} />
                    </Td>
                    <Td numeric>{formatCount(job.files.length)}</Td>
                    <Td numeric>{formatCount(job.row_count)}</Td>
                    <Td numeric>{formatCount(job.valid_count)}</Td>
                    <Td numeric>{formatCount(job.rejected_count)}</Td>
                    <Td className="whitespace-nowrap">{job.created_by.display_name}</Td>
                  </tr>
                ))}
              </DataTable>
              <Pagination
                label="Importe"
                page={data.page}
                pageSize={data.page_size}
                total={data.total}
                onPage={(page) => update({ seite: page === 1 ? null : String(page) })}
              />
            </>
          )
        }
      </QueryView>
    </Panel>
  );
}
