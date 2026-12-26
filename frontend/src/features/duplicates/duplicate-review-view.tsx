"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { CopyCheck, MousePointerClick } from "lucide-react";
import { DuplicateStatusBadge } from "@/components/ui/badge";
import { PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { EmptyState } from "@/components/ui/states";
import { Pagination } from "@/components/ui/table";
import { useRuns } from "@/features/assessments/queries";
import { DatasetGate } from "@/features/datasets/dataset-gate";
import { DuplicateDetailPanel } from "@/features/duplicates/duplicate-detail-panel";
import { FilterSelect } from "@/features/issues/issue-list";
import { api } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import { cn } from "@/lib/cn";
import { formatScore } from "@/lib/format";
import { DUPLICATE_STATUS_LABELS, ENTITY_LABELS, ENTITY_LABELS_SINGULAR, MATCH_METHOD_LABELS } from "@/lib/labels";
import { oneOf, pageFrom, useUrlState } from "@/lib/url-state";
import {
  type DatasetOut,
  DUPLICATE_STATUSES,
  type DuplicateOut,
  ENTITY_TYPES,
  type Page,
} from "@/types/api";

const SORTS = {
  "score-desc": "Ähnlichste zuerst",
  "score-asc": "Unähnlichste zuerst",
  "created_at-desc": "Neueste zuerst",
  "status-asc": "Nach Status",
} as const;
const SORT_IDS = Object.keys(SORTS) as (keyof typeof SORTS)[];
const MIN_SCORES = ["80", "90", "95"] as const;

export function DuplicateReviewView() {
  return (
    <DatasetGate title="Dublettenprüfung">{(dataset) => <DuplicateContent key={dataset.id} dataset={dataset} />}</DatasetGate>
  );
}

function DuplicateContent({ dataset }: { dataset: DatasetOut }) {
  const { get, update } = useUrlState();
  const selected = get("paar");
  useRuns(dataset.id); // refreshes the list when a run ends
  const status = oneOf(get("status"), DUPLICATE_STATUSES);
  const entityType = oneOf(get("objekttyp"), ENTITY_TYPES);
  const minScore = oneOf(get("mindestwert"), MIN_SCORES);
  const sortKey = oneOf(get("sortierung"), SORT_IDS) || "score-desc";
  const [sort, order] = sortKey.split("-");
  const filter = {
    dataset_id: dataset.id,
    status,
    entity_type: entityType,
    min_score: minScore,
    sort,
    order,
    page: pageFrom(get("seite")),
    page_size: 20,
  };
  const duplicates = useQuery({
    queryKey: [KEYS.duplicates, "list", filter],
    queryFn: ({ signal }) => api.get<Page<DuplicateOut>>("/duplicates", filter, signal),
    placeholderData: keepPreviousData,
  });
  const setFilter = (key: string, value: string) => update({ [key]: value, seite: null });

  return (
    <>
      <PageHeader
        title="Dublettenprüfung"
        description="Mögliche Dubletten der letzten Prüfung vergleichen. Zusammengeführt wird hier nichts, die Entscheidung trifft immer ein Mensch."
      />
      <div className="grid gap-6 xl:grid-cols-[minmax(20rem,1fr)_minmax(0,2fr)] xl:items-start">
        <Panel title="Kandidaten" flush className={cn(selected && "hidden xl:block")}>
          <div className="grid grid-cols-2 gap-3 px-4 pb-4">
            <FilterSelect
              label="Status"
              value={status}
              onChange={(value) => setFilter("status", value)}
              options={[
                ["", "Alle"],
                ...DUPLICATE_STATUSES.map((item) => [item, DUPLICATE_STATUS_LABELS[item]] as const),
              ]}
            />
            <FilterSelect
              label="Objekttyp"
              value={entityType}
              onChange={(value) => setFilter("objekttyp", value)}
              options={[["", "Alle"], ...ENTITY_TYPES.map((item) => [item, ENTITY_LABELS[item]] as const)]}
            />
            <FilterSelect
              label="Ähnlichkeit"
              value={minScore}
              onChange={(value) => setFilter("mindestwert", value)}
              options={[["", "Alle Werte"], ...MIN_SCORES.map((item) => [item, `ab ${item}`] as const)]}
            />
            <FilterSelect
              label="Sortierung"
              value={sortKey}
              onChange={(value) => setFilter("sortierung", value === "score-desc" ? "" : value)}
              options={SORT_IDS.map((item) => [item, SORTS[item]] as const)}
            />
          </div>
          <QueryView query={duplicates} rows={8}>
            {(data) =>
              data.total === 0 ? (
                <EmptyState icon={CopyCheck} title="Keine Kandidaten gefunden">
                  {status || entityType || minScore
                    ? "Kein Paar passt zu den gewählten Filtern."
                    : "Es liegt noch keine abgeschlossene Prüfung vor oder sie hat keine ähnlichen Datensätze gefunden."}
                </EmptyState>
              ) : (
                <>
                  <ul aria-label="Dublettenkandidaten" className="divide-y divide-line border-t border-line">
                    {data.items.map((item) => (
                      <li key={item.id}>
                        <CandidateButton
                          item={item}
                          active={item.id === selected}
                          onSelect={() => update({ paar: item.id }, "push")}
                        />
                      </li>
                    ))}
                  </ul>
                  <Pagination
                    label="Paare"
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
        {selected ? (
          <DuplicateDetailPanel
            key={selected}
            id={selected}
            datasetId={dataset.id}
            onBack={() => update({ paar: null })}
          />
        ) : (
          <div className="hidden rounded-lg border border-line bg-surface xl:block">
            <EmptyState icon={MousePointerClick} title="Kein Paar ausgewählt">
              Wählen Sie links einen Kandidaten, um beide Datensätze Feld für Feld zu vergleichen.
            </EmptyState>
          </div>
        )}
      </div>
    </>
  );
}

function CandidateButton({ item, active, onSelect }: { item: DuplicateOut; active: boolean; onSelect: () => void }) {
  return (
    <button
      type="button"
      aria-current={active ? "true" : undefined}
      onClick={onSelect}
      className={cn(
        "grid w-full grid-cols-[3.5rem_minmax(0,1fr)] gap-3 px-4 py-3 text-left transition-colors duration-300 ease-settle focus-visible:-outline-offset-2",
        active ? "bg-accent-soft" : "hover:bg-sunken/60",
      )}
    >
      <span className="text-xl font-semibold">{formatScore(item.score)}</span>
      <span className="min-w-0">
        <CandidateRecord id={item.key_a} label={item.label_a} />
        <CandidateRecord id={item.key_b} label={item.label_b} />
        <span className="mt-1 flex flex-wrap items-center gap-2 text-xs text-ink-soft">
          <DuplicateStatusBadge value={item.status} />
          {ENTITY_LABELS_SINGULAR[item.entity_type]}, {MATCH_METHOD_LABELS[item.method]}
        </span>
      </span>
    </button>
  );
}

/** The label holds masked personal data and can be equal for both records, only the key identifies them. */
function CandidateRecord({ id, label }: { id: string; label: string }) {
  return (
    <span className="flex gap-2">
      <span className="shrink-0 font-mono font-medium">{id}</span>
      {label !== id && <span className="truncate text-ink-soft">{label}</span>}
    </span>
  );
}
