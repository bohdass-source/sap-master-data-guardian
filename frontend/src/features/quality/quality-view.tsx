"use client";

import { Play, ShieldCheck } from "lucide-react";
import { type ReactNode, useState } from "react";
import { BarList } from "@/components/charts/bar-list";
import { ReadinessBadge, RunStatusBadge, SeverityBadge } from "@/components/ui/badge";
import { Button, TEXT_LINK } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { EmptyState, Notice } from "@/components/ui/states";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tabs } from "@/components/ui/tabs";
import { StartAssessmentDialog } from "@/features/assessments/assessment-starter";
import { useRunDetail, useRuns } from "@/features/assessments/queries";
import { RunStatusNotice } from "@/features/assessments/run-status-notice";
import { DatasetGate } from "@/features/datasets/dataset-gate";
import { IssueList } from "@/features/issues/issue-list";
import { EntityMetricsTable } from "@/features/quality/entity-metrics-table";
import { RuleDialog } from "@/features/quality/rule-dialog";
import { useCan } from "@/features/session/session";
import { formatCount, formatDate, formatDateTime, formatScore } from "@/lib/format";
import { CATEGORY_LABELS } from "@/lib/labels";
import { oneOf, useUrlState } from "@/lib/url-state";
import { type AssessmentOut, type DatasetOut, RULE_CATEGORIES, type RunMetrics } from "@/types/api";

const VIEWS = [
  { id: "befunde", label: "Befunde" },
  { id: "regeln", label: "Regeln" },
  { id: "kategorien", label: "Kategorien" },
  { id: "objekttypen", label: "Objekttypen" },
  { id: "laeufe", label: "Prüfläufe" },
] as const;
const VIEW_IDS = VIEWS.map((view) => view.id);

export function QualityView() {
  return (
    <DatasetGate title="Datenqualität">{(dataset) => <QualityContent key={dataset.id} dataset={dataset} />}</DatasetGate>
  );
}

function QualityContent({ dataset }: { dataset: DatasetOut }) {
  const can = useCan();
  const { get, update } = useUrlState();
  const runs = useRuns(dataset.id);
  const [starting, setStarting] = useState(false);

  const view = oneOf(get("ansicht"), VIEW_IDS) || "befunde";
  const completed = runs.data?.items.filter((run) => run.status === "completed") ?? [];
  const run = completed.find((item) => item.id === get("lauf")) ?? completed[0];
  const canStart = can("assessment:run") && dataset.latest_snapshot !== null;

  return (
    <>
      <PageHeader
        title="Datenqualität"
        description="Regeln prüfen jede Version vollständig. Die Ergebnisse eines Laufs ändern sich nachträglich nicht."
        actions={
          canStart && (
            <Button variant="primary" icon={Play} onClick={() => setStarting(true)}>
              Neue Prüfung
            </Button>
          )
        }
      />
      <StartAssessmentDialog
        open={starting}
        onClose={() => setStarting(false)}
        datasetId={dataset.id}
        onStarted={() => {
          setStarting(false);
          update({ lauf: null });
        }}
      />
      <RunStatusNotice run={runs.data?.items[0]} />
      {run && get("lauf") && run.id !== get("lauf") && (
        <Notice tone="warning" className="mb-4" title="Der gewünschte Prüflauf wurde nicht gefunden">
          Er gehört nicht zu diesem Datenbestand oder ist nicht abgeschlossen. Sie sehen den neuesten Lauf.
        </Notice>
      )}
      {runs.data && completed.length > 1 && (
        <Field label="Ergebnisse aus" className="mb-4 max-w-lg">
          {(control) => (
            <Select
              {...control}
              value={run?.id}
              onChange={(event) =>
                update({ lauf: event.target.value === completed[0]?.id ? null : event.target.value, seite: null })
              }
            >
              {completed.map((item) => (
                <option key={item.id} value={item.id}>
                  Version {item.snapshot_version}, {formatDateTime(item.finished_at)}, {item.profile_name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <QueryView query={runs} rows={8}>
        {(data) =>
          run ? (
            <Tabs
              label="Ansicht der Datenqualität"
              items={VIEWS}
              active={view}
              onChange={(next) => update({ ansicht: next === "befunde" ? null : next })}
            >
              {view === "befunde" && (
                <Panel title={`Befunde aus Version ${run.snapshot_version}`} flush>
                  <IssueList datasetId={dataset.id} runId={run.id} defaultStatus="alle" />
                </Panel>
              )}
              {view === "regeln" && <WithMetrics run={run}>{(metrics) => <RuleTable metrics={metrics} />}</WithMetrics>}
              {view === "kategorien" && (
                <WithMetrics run={run}>{(metrics) => <CategoryView metrics={metrics} runId={run.id} />}</WithMetrics>
              )}
              {view === "objekttypen" && (
                <WithMetrics run={run}>
                  {(metrics) => (
                    <Panel title="Kennzahlen je Objekttyp" flush>
                      <EntityMetricsTable entities={metrics.entities} runId={run.id} />
                    </Panel>
                  )}
                </WithMetrics>
              )}
              {view === "laeufe" && <RunTable runs={data.items} />}
            </Tabs>
          ) : (
            <div className="space-y-6">
              <div className="rounded-lg border border-line bg-surface">
                <EmptyState
                  icon={ShieldCheck}
                  title="Noch keine abgeschlossene Prüfung"
                  actions={
                    canStart && (
                      <Button variant="primary" icon={Play} onClick={() => setStarting(true)}>
                        Erste Prüfung starten
                      </Button>
                    )
                  }
                >
                  {dataset.latest_snapshot
                    ? "Nach der ersten Prüfung sehen Sie hier alle Befunde und Kennzahlen je Regel."
                    : "Übernehmen Sie zuerst einen Import in diesen Datenbestand."}
                </EmptyState>
              </div>
              {data.items.length > 0 && <RunTable runs={data.items} />}
            </div>
          )
        }
      </QueryView>
    </>
  );
}

function WithMetrics({ run, children }: { run: AssessmentOut; children: (metrics: RunMetrics) => ReactNode }) {
  const detail = useRunDetail(run.id);
  return (
    <QueryView query={detail} rows={8}>
      {({ metrics }) => (metrics ? children(metrics) : <p>Zu diesem Lauf sind keine Kennzahlen gespeichert.</p>)}
    </QueryView>
  );
}

function RuleTable({ metrics }: { metrics: RunMetrics }) {
  const { update } = useUrlState();
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <Panel title="Ausgeführte Regeln" description="Eine Zeile je aktiver Regel dieses Laufs" flush>
      <DataTable
        label="Ausgeführte Regeln"
        head={
          <>
            <Th>Regel</Th>
            <Th>Kategorie</Th>
            <Th>Schweregrad</Th>
            <Th numeric>Geprüft</Th>
            <Th numeric>Betroffen</Th>
            <Th numeric>Befunde</Th>
          </>
        }
      >
        {metrics.rules.map((rule) => (
          <tr key={rule.rule_code}>
            <Td className="min-w-64">
              <button
                type="button"
                className={`${TEXT_LINK} text-left`}
                onClick={() => setSelected(rule.rule_code)}
                aria-label={`Regel ${rule.rule_code} ${rule.name_de} ansehen`}
              >
                {rule.rule_code} {rule.name_de}
              </button>
            </Td>
            <Td className="whitespace-nowrap">{CATEGORY_LABELS[rule.category]}</Td>
            <Td>
              <SeverityBadge value={rule.severity} />
            </Td>
            <Td numeric>{formatCount(rule.checked_records)}</Td>
            <Td numeric>{formatCount(rule.affected_records)}</Td>
            <Td numeric>
              {rule.findings > 0 ? (
                <button
                  type="button"
                  className={TEXT_LINK}
                  aria-label={`${formatCount(rule.findings)} Befunde zu ${rule.rule_code} anzeigen`}
                  onClick={() =>
                    update(
                      {
                        ansicht: null,
                        regel: rule.rule_code,
                        status: null,
                        schweregrad: null,
                        objekttyp: null,
                        kategorie: null,
                        blockierend: null,
                        zugewiesen: null,
                        suche: null,
                        seite: null,
                      },
                      "push",
                    )
                  }
                >
                  {formatCount(rule.findings)}
                </button>
              ) : (
                formatCount(rule.findings)
              )}
            </Td>
          </tr>
        ))}
      </DataTable>
      <RuleDialog ruleCode={selected} onClose={() => setSelected(null)} />
    </Panel>
  );
}

function CategoryView({ metrics, runId }: { metrics: RunMetrics; runId: string }) {
  return (
    <Panel title="Befunde nach Kategorie">
      <BarList
        rows={RULE_CATEGORIES.map((category) => ({
          key: category,
          label: CATEGORY_LABELS[category],
          href: `/datenqualitaet?kategorie=${category}&lauf=${runId}`,
          segments: [
            {
              label: CATEGORY_LABELS[category],
              value: metrics.issues_by_category[category] ?? 0,
              color: "bg-accent",
            },
          ],
        }))}
      />
    </Panel>
  );
}

function RunTable({ runs }: { runs: AssessmentOut[] }) {
  const error = runs.find((run) => run.status === "failed" && run.error_message);
  return (
    <Panel
      title="Prüfläufe"
      description={error ? "Bei fehlgeschlagenen Läufen steht die Ursache unter dem Status." : undefined}
      flush
    >
      <DataTable
        label="Prüfläufe"
        head={
          <>
            <Th>Angefordert</Th>
            <Th>Version</Th>
            <Th>Profil</Th>
            <Th>Stichtag</Th>
            <Th>Status</Th>
            <Th numeric>Score</Th>
            <Th>Bewertung</Th>
            <Th numeric>Befunde</Th>
            <Th numeric>Blockierend</Th>
          </>
        }
      >
        {runs.map((run) => (
          <tr key={run.id}>
            <Td className="whitespace-nowrap">
              {formatDateTime(run.created_at)}
              <span className="block text-xs text-ink-soft">{run.requested_by?.display_name ?? "System"}</span>
            </Td>
            <Td>{run.snapshot_version}</Td>
            <Td className="min-w-48">{run.profile_name}</Td>
            <Td>{formatDate(run.as_of_date)}</Td>
            <Td className="min-w-40">
              <RunStatusBadge value={run.status} />
              {run.error_message && <span className="mt-1 block text-xs">{run.error_message}</span>}
            </Td>
            <Td numeric>{formatScore(run.score)}</Td>
            <Td>{run.status === "completed" ? <ReadinessBadge value={run.readiness_status} /> : "–"}</Td>
            <Td numeric>{formatCount(run.issues_total)}</Td>
            <Td numeric>{formatCount(run.blocking_issues)}</Td>
          </tr>
        ))}
      </DataTable>
    </Panel>
  );
}
