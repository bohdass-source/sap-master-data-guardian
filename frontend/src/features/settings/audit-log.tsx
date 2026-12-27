"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import { Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { EmptyState } from "@/components/ui/states";
import { DataTable, Pagination, Td, Th } from "@/components/ui/table";
import { useDatasetSelection } from "@/features/datasets/dataset-context";
import { useFieldLabel } from "@/features/datasets/queries";
import { FilterSelect } from "@/features/issues/issue-list";
import { describeEvent } from "@/features/settings/audit-details";
import { api } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import { formatDateTime } from "@/lib/format";
import { OBJECT_TYPE_LABELS } from "@/lib/labels";
import { oneOf, pageFrom, useUrlState } from "@/lib/url-state";
import type { Page, TimelineEntry } from "@/types/api";

const OBJECT_TYPES = [
  "user",
  "dataset",
  "import",
  "snapshot",
  "assessment",
  "issue",
  "proposal",
  "duplicate",
  "rule",
  "profile",
  "mapping_profile",
  "report",
  "ai_generation",
] as const;

export function AuditLog() {
  const { get, update } = useUrlState();
  const { current } = useDatasetSelection();
  const fieldLabel = useFieldLabel();
  const onlyCurrent = get("umfang") === "datenbestand" && current !== null;
  const filter = {
    dataset_id: onlyCurrent ? current.id : undefined,
    object_type: oneOf(get("objekt"), OBJECT_TYPES),
    page: pageFrom(get("seite")),
    page_size: 50,
  };
  const events = useQuery({
    queryKey: [KEYS.audit, filter],
    queryFn: ({ signal }) => api.get<Page<TimelineEntry>>("/audit", filter, signal),
    placeholderData: keepPreviousData,
  });

  return (
    <Panel
      title="Protokoll"
      description="Wer hat wann was geändert. Werte aus den Stammdaten werden nicht protokolliert."
      flush
    >
      <div className="grid gap-3 px-4 pb-4 sm:grid-cols-2 lg:max-w-2xl">
        <FilterSelect
          label="Umfang"
          value={onlyCurrent ? "datenbestand" : ""}
          onChange={(value) => update({ umfang: value, seite: null })}
          options={[
            ["", "Gesamte Anwendung"],
            ["datenbestand", "Nur gewählter Datenbestand"],
          ]}
        />
        <FilterSelect
          label="Objekt"
          value={filter.object_type}
          onChange={(value) => update({ objekt: value, seite: null })}
          options={[["", "Alle"], ...OBJECT_TYPES.map((type) => [type, OBJECT_TYPE_LABELS[type] ?? type] as const)]}
        />
      </div>
      <QueryView query={events} rows={8}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState icon={ScrollText} title="Keine Einträge gefunden" />
          ) : (
            <>
              <DataTable
                label="Protokoll"
                head={
                  <>
                    <Th>Zeitpunkt</Th>
                    <Th>Person</Th>
                    <Th>Ereignis</Th>
                    <Th>Objekt</Th>
                    <Th>Datenbestand</Th>
                  </>
                }
              >
                {data.items.map((entry) => (
                  <tr key={entry.id}>
                    <Td className="whitespace-nowrap">{formatDateTime(entry.created_at)}</Td>
                    <Td className="whitespace-nowrap">{entry.actor_name}</Td>
                    <Td className="min-w-64">
                      {entry.action_label}
                      {describeEvent(entry, fieldLabel).map((line) => (
                        <span key={line} className="block text-xs text-ink-soft">
                          {line}
                        </span>
                      ))}
                    </Td>
                    <Td>
                      {OBJECT_TYPE_LABELS[entry.object_type] ?? "Sonstiges"}
                      {entry.object_name ? (
                        <span className="block text-xs text-ink-soft">{entry.object_name}</span>
                      ) : (
                        entry.object_id && (
                          <span className="block font-mono text-xs text-ink-soft">{entry.object_id}</span>
                        )
                      )}
                    </Td>
                    <Td className="min-w-40">{entry.dataset_id === null ? "–" : (entry.dataset_name ?? "Endgültig entfernt")}</Td>
                  </tr>
                ))}
              </DataTable>
              <Pagination
                label="Einträge"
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
