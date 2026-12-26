"use client";

import { ListFilter, OctagonAlert, SearchX } from "lucide-react";
import Link from "next/link";
import { useCallback } from "react";
import { Badge, IssueStatusBadge, SeverityBadge } from "@/components/ui/badge";
import { Button, TEXT_LINK } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { QueryView } from "@/components/ui/query-view";
import { SearchField } from "@/components/ui/search-field";
import { EmptyState } from "@/components/ui/states";
import { DataTable, Pagination, SortTh, Td, Th } from "@/components/ui/table";
import { useFieldLabel } from "@/features/datasets/queries";
import { useIssues, useRules } from "@/features/issues/queries";
import type { Query } from "@/lib/api-client";
import { formatDate } from "@/lib/format";
import {
  CATEGORY_LABELS,
  ENTITY_LABELS,
  ENTITY_LABELS_SINGULAR,
  ISSUE_STATUS_LABELS,
  SEVERITY_LABELS,
} from "@/lib/labels";
import { oneOf, pageFrom, useUrlState } from "@/lib/url-state";
import {
  ENTITY_TYPES,
  ISSUE_STATUSES,
  type IssueOut,
  type IssueStatus,
  RULE_CATEGORIES,
  SEVERITIES,
  type SortOrder,
} from "@/types/api";

const PAGE_SIZE = 25;
const SORT_COLUMNS = ["severity", "rule_code", "status", "entity_id", "created_at"] as const;
const PENDING: readonly IssueStatus[] = ["open", "in_review"];
const STATUS_FILTERS = ["alle", "in_arbeit", ...ISSUE_STATUSES] as const;

const FILTER_PARAMS = [
  "suche",
  "status",
  "schweregrad",
  "regel",
  "objekttyp",
  "kategorie",
  "blockierend",
  "zugewiesen",
  "seite",
] as const;

interface IssueListProps {
  datasetId: string;
  /** Without a run the API uses the latest completed one. */
  runId?: string;
  /** The work queue starts with undecided findings, the quality view with all of them. */
  defaultStatus: "alle" | "in_arbeit";
}

export function IssueList({ datasetId, runId, defaultStatus }: IssueListProps) {
  const { get, update } = useUrlState();
  const rules = useRules();
  const fieldLabel = useFieldLabel();

  const page = pageFrom(get("seite"));
  const status = oneOf(get("status"), STATUS_FILTERS) || defaultStatus;
  const sort = oneOf(get("sortierung"), SORT_COLUMNS) || "severity";
  const order: SortOrder = oneOf(get("richtung"), ["asc", "desc"] as const) || "desc";
  const filter: Query = {
    dataset_id: datasetId,
    run_id: runId,
    search: get("suche"),
    status: status === "alle" ? undefined : status === "in_arbeit" ? PENDING : [status],
    severity: oneOf(get("schweregrad"), SEVERITIES),
    rule_code: get("regel"),
    entity_type: oneOf(get("objekttyp"), ENTITY_TYPES),
    category: oneOf(get("kategorie"), RULE_CATEGORIES),
    blocking: get("blockierend") === "ja" ? true : undefined,
    assigned_to: get("zugewiesen") === "mir" ? "me" : undefined,
    sort,
    order,
    page,
    page_size: PAGE_SIZE,
  };
  const issues = useIssues(filter);

  const setFilter = (key: string, value: string) => update({ [key]: value, seite: null });
  const onSearch = useCallback((value: string) => update({ suche: value, seite: null }), [update]);
  const onSort = (column: string, next: SortOrder) =>
    update({ sortierung: column, richtung: next, seite: null });
  const filtered = FILTER_PARAMS.some((key) => key !== "seite" && get(key) !== "");
  const reset = () => update(Object.fromEntries(FILTER_PARAMS.map((key) => [key, null])));

  return (
    <div>
      <div className="grid grid-cols-2 gap-3 px-4 pb-4 md:grid-cols-4 2xl:grid-cols-8" role="search">
        <SearchField
          label="Suche"
          value={get("suche")}
          placeholder="Schlüssel oder Text"
          onSearch={onSearch}
          className="col-span-2 md:col-span-1 2xl:col-span-2"
        />
        <FilterSelect
          label="Status"
          value={status}
          onChange={(value) => setFilter("status", value === defaultStatus ? "" : value)}
          options={[
            ["alle", "Alle"],
            ["in_arbeit", "Offen und in Prüfung"],
            ...ISSUE_STATUSES.map((item) => [item, ISSUE_STATUS_LABELS[item]] as const),
          ]}
        />
        <FilterSelect
          label="Schweregrad"
          value={get("schweregrad")}
          onChange={(value) => setFilter("schweregrad", value)}
          options={[["", "Alle"], ...SEVERITIES.map((item) => [item, SEVERITY_LABELS[item]] as const)]}
        />
        <FilterSelect
          label="Regel"
          value={get("regel")}
          onChange={(value) => setFilter("regel", value)}
          options={[
            ["", "Alle"],
            ...(rules.data ?? []).map((rule) => [rule.rule_code, `${rule.rule_code} ${rule.name_de}`] as const),
          ]}
        />
        <FilterSelect
          label="Objekttyp"
          value={get("objekttyp")}
          onChange={(value) => setFilter("objekttyp", value)}
          options={[["", "Alle"], ...ENTITY_TYPES.map((item) => [item, ENTITY_LABELS[item]] as const)]}
        />
        <FilterSelect
          label="Kategorie"
          value={get("kategorie")}
          onChange={(value) => setFilter("kategorie", value)}
          options={[["", "Alle"], ...RULE_CATEGORIES.map((item) => [item, CATEGORY_LABELS[item]] as const)]}
        />
        <FilterSelect
          label="Eingrenzung"
          value={get("zugewiesen") === "mir" ? "mir" : get("blockierend") === "ja" ? "blockierend" : ""}
          onChange={(value) =>
            update({
              zugewiesen: value === "mir" ? "mir" : null,
              blockierend: value === "blockierend" ? "ja" : null,
              seite: null,
            })
          }
          options={[
            ["", "Keine"],
            ["mir", "Mir zugewiesen"],
            ["blockierend", "Nur blockierende"],
          ]}
        />
      </div>
      {filtered && (
        <div className="px-4 pb-3">
          <Button size="sm" variant="ghost" icon={ListFilter} onClick={reset}>
            Filter zurücksetzen
          </Button>
        </div>
      )}
      <QueryView query={issues} rows={8}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState
              icon={SearchX}
              title="Keine Befunde gefunden"
              actions={filtered && <Button onClick={reset}>Alle Filter entfernen</Button>}
            >
              {filtered
                ? "Kein Befund passt zu den gewählten Filtern."
                : "Es liegt noch keine abgeschlossene Prüfung vor oder sie hat keine passenden Befunde ergeben."}
            </EmptyState>
          ) : (
            <>
              <DataTable
                label="Befunde"
                head={
                  <>
                    <SortTh column="severity" sort={sort} order={order} onSort={onSort}>
                      Schweregrad
                    </SortTh>
                    <SortTh column="entity_id" sort={sort} order={order} onSort={onSort}>
                      Objekt
                    </SortTh>
                    <Th>Befund</Th>
                    <SortTh column="rule_code" sort={sort} order={order} onSort={onSort}>
                      Regel
                    </SortTh>
                    <SortTh column="status" sort={sort} order={order} onSort={onSort}>
                      Status
                    </SortTh>
                    <Th>Zugewiesen an</Th>
                    <SortTh column="created_at" sort={sort} order={order} onSort={onSort}>
                      Erkannt am
                    </SortTh>
                  </>
                }
              >
                {data.items.map((issue) => (
                  <IssueRow
                    key={issue.id}
                    issue={issue}
                    fieldName={issue.field ? fieldLabel(issue.entity_type, issue.field) : null}
                  />
                ))}
              </DataTable>
              <Pagination
                label="Befunde"
                page={data.page}
                pageSize={data.page_size}
                total={data.total}
                onPage={(next) => update({ seite: next === 1 ? null : String(next) })}
              />
            </>
          )
        }
      </QueryView>
    </div>
  );
}

interface FilterSelectProps {
  label: string;
  value: string;
  options: readonly (readonly [value: string, label: string])[];
  onChange: (value: string) => void;
}

export function FilterSelect({ label, value, options, onChange }: FilterSelectProps) {
  return (
    <Field label={label}>
      {(control) => (
        <Select {...control} value={value} onChange={(event) => onChange(event.target.value)}>
          {options.map(([optionValue, text]) => (
            <option key={optionValue} value={optionValue}>
              {text}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

function IssueRow({ issue, fieldName }: { issue: IssueOut; fieldName: string | null }) {
  return (
    <tr className="hover:bg-sunken/40">
      <Td>
        <span className="flex flex-col items-start gap-1">
          <SeverityBadge value={issue.severity} />
          {issue.blocking && (
            <Badge tone="critical" icon={OctagonAlert}>
              Blockierend
            </Badge>
          )}
        </span>
      </Td>
      <Td>
        <Link
          href={`/fehlerbearbeitung/${issue.id}`}
          aria-label={`Befund ${issue.rule_code} zu ${issue.entity_id} öffnen`}
          className={TEXT_LINK}
        >
          <span className="font-mono">{issue.entity_id}</span>
        </Link>
        <span className="block text-xs whitespace-nowrap text-ink-soft">
          {ENTITY_LABELS_SINGULAR[issue.entity_type]}
        </span>
      </Td>
      <Td className="min-w-72">
        {issue.description}
        {fieldName && <span className="block text-xs text-ink-soft">Feld: {fieldName}</span>}
      </Td>
      <Td className="min-w-32">
        {issue.rule_code}
        <span className="block text-xs text-ink-soft">{issue.rule_name}</span>
      </Td>
      <Td>
        <IssueStatusBadge value={issue.status} />
      </Td>
      <Td className="whitespace-nowrap">{issue.assigned_to?.display_name ?? "Niemand"}</Td>
      <Td className="whitespace-nowrap">{formatDate(issue.created_at)}</Td>
    </tr>
  );
}
