"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CircleCheck, Play, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useState } from "react";
import { BarList } from "@/components/charts/bar-list";
import { TrendChart } from "@/components/charts/trend-chart";
import { ReadinessBadge, SEVERITY_LOOK, SeverityBadge, ImportStatusBadge } from "@/components/ui/badge";
import { Button, LinkButton, TEXT_LINK } from "@/components/ui/button";
import { Meter } from "@/components/ui/meter";
import { DetailList, PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { EmptyState } from "@/components/ui/states";
import { DataTable, Td, Th } from "@/components/ui/table";
import { StartAssessmentDialog } from "@/features/assessments/assessment-starter";
import { useRuns } from "@/features/assessments/queries";
import { RunStatusNotice } from "@/features/assessments/run-status-notice";
import { DatasetGate } from "@/features/datasets/dataset-gate";
import { useIssues } from "@/features/issues/queries";
import { useCan } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import {
  formatCount,
  formatDate,
  formatDateTime,
  formatDuration,
  formatPercent,
  formatScore,
} from "@/lib/format";
import { ENTITY_LABELS, ENTITY_LABELS_SINGULAR, IMPORT_SOURCE_LABELS, SEVERITY_LABELS } from "@/lib/labels";
import {
  type AssessmentOut,
  type DashboardOut,
  type DatasetOut,
  type ImportJobOut,
  type Page,
  type ReviewProgress,
  type RunMetrics,
  SEVERITIES,
  type TrendPoint,
} from "@/types/api";

export function Overview() {
  return (
    <DatasetGate title="Übersicht">{(dataset) => <OverviewContent key={dataset.id} dataset={dataset} />}</DatasetGate>
  );
}

function OverviewContent({ dataset }: { dataset: DatasetOut }) {
  const [starting, setStarting] = useState(false);
  const can = useCan();
  const runs = useRuns(dataset.id);
  const dashboard = useQuery({
    queryKey: [KEYS.dashboard, dataset.id],
    queryFn: ({ signal }) => api.get<DashboardOut>("/dashboard", { dataset_id: dataset.id }, signal),
  });
  const canStart = can("assessment:run") && dataset.latest_snapshot !== null;

  return (
    <>
      <PageHeader
        title="Übersicht"
        description={`Ergebnisse für „${dataset.name}“${dataset.is_synthetic ? ", synthetische Daten" : ""}`}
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
        onStarted={() => setStarting(false)}
      />
      <RunStatusNotice run={runs.data?.items[0]} />
      <QueryView query={dashboard} rows={8}>
        {({ assessment, metrics, ...data }) =>
          assessment && metrics ? (
            <Results assessment={assessment} metrics={metrics} data={data} datasetId={dataset.id} />
          ) : (
            <div className="space-y-6">
              <div className="rounded-lg border border-line bg-surface">
                <EmptyState
                  icon={ShieldCheck}
                  title="Für diesen Datenbestand liegt noch keine abgeschlossene Prüfung vor"
                  actions={
                    canStart ? (
                      <Button variant="primary" icon={Play} onClick={() => setStarting(true)}>
                        Erste Prüfung starten
                      </Button>
                    ) : (
                      can("dataset:import") && (
                        <LinkButton href="/datenimport" variant="primary">
                          Zum Datenimport
                        </LinkButton>
                      )
                    )
                  }
                >
                  {dataset.latest_snapshot
                    ? "Kennzahlen erscheinen hier, sobald eine Prüfung abgeschlossen ist."
                    : "Übernehmen Sie zuerst einen Import. Danach können Sie die Prüfung starten."}
                </EmptyState>
              </div>
              <RecentImports datasetId={dataset.id} />
            </div>
          )
        }
      </QueryView>
    </>
  );
}

interface ResultsProps {
  assessment: AssessmentOut;
  metrics: RunMetrics;
  data: Pick<DashboardOut, "readiness" | "review" | "critical_issues" | "trend">;
  datasetId: string;
}

function Results({ assessment, metrics, data, datasetId }: ResultsProps) {
  const { readiness, review, critical_issues: criticalIssues, trend } = data;
  const status = readiness?.status ?? assessment.readiness_status;
  return (
    <div className="space-y-6">
      <ResultBanner assessment={assessment} metrics={metrics} />
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-5">
        <KpiTile
          label="Readiness-Score"
          value={formatScore(readiness?.score ?? assessment.score)}
          unit="von 100"
          href="/migrationsbereitschaft"
        >
          <ReadinessBadge value={status} />
        </KpiTile>
        <KpiTile
          label="Kritische Befunde"
          value={formatCount(criticalIssues)}
          href="/datenqualitaet?schweregrad=critical&status=in_arbeit"
        >
          noch nicht entschieden
        </KpiTile>
        <KpiTile
          label="Dublettenkandidaten"
          value={formatCount(review?.duplicates_total ?? metrics.duplicate_candidates)}
          href="/dubletten"
        >
          {review
            ? `${formatCount(review.duplicates_open)} davon nicht entschieden`
            : "Datensätze in möglichen Paaren"}
        </KpiTile>
        <KpiTile
          label="Vollständigkeit"
          value={formatPercent(metrics.completeness_percent)}
          href="/migrationsbereitschaft?ansicht=objekttypen"
        >
          der Pflichtfelder im Profil
        </KpiTile>
        <KpiTile
          label="Referenzverletzungen"
          value={formatCount(metrics.reference_violations)}
          href="/datenqualitaet?kategorie=referential_integrity"
        >
          Verweise ohne gültiges Ziel
        </KpiTile>
      </div>

      <div className="grid gap-6 xl:grid-cols-3 xl:items-start">
        <Panel
          title="Befunde nach Objekttyp"
          className="xl:col-span-2"
          actions={
            <Link href="/datenqualitaet?ansicht=objekttypen" className={TEXT_LINK}>
              Als Tabelle ansehen
            </Link>
          }
        >
          <IssuesByEntity metrics={metrics} />
        </Panel>
        <Panel title="Befunde nach Schweregrad">
          <BarList
            rows={SEVERITIES.map((severity) => {
              const Icon = SEVERITY_LOOK[severity][1];
              return {
                key: severity,
                href: `/datenqualitaet?schweregrad=${severity}`,
                label: (
                  <span className="flex items-center gap-2">
                    <Icon aria-hidden className="size-4 text-ink-soft" />
                    {SEVERITY_LABELS[severity]}
                  </span>
                ),
                segments: [
                  {
                    label: SEVERITY_LABELS[severity],
                    value: metrics.issues_by_severity[severity] ?? 0,
                    color: { critical: "bg-critical", high: "bg-high", medium: "bg-medium", low: "bg-low" }[severity],
                  },
                ],
              };
            })}
          />
          {review && <Progress review={review} />}
        </Panel>
      </div>

      <TopIssues datasetId={datasetId} />

      <div className="grid gap-6 xl:grid-cols-2 xl:items-start">
        <Trend points={trend} />
        <RecentImports datasetId={datasetId} />
      </div>
    </div>
  );
}

function ResultBanner({ assessment, metrics }: { assessment: AssessmentOut; metrics: RunMetrics }) {
  const can = useCan();
  return (
    <section
      aria-label="Ergebnis der letzten Prüfung"
      className="on-shell rounded-lg bg-shell p-4 text-shell-text lg:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
            <CircleCheck aria-hidden className="size-5 shrink-0 text-aurora" />
            Datenqualitätsprüfung abgeschlossen
          </h2>
          <p className="mt-1">
            Version {assessment.snapshot_version}, Profil „{assessment.profile_name}“, Stichtag{" "}
            {formatDate(assessment.as_of_date)}, beendet am {formatDateTime(assessment.finished_at)}
          </p>
        </div>
        <Link
          href="/fehlerbearbeitung"
          className="inline-flex min-h-10 items-center gap-2 rounded-md bg-shell-raised px-4 font-semibold text-white transition-colors duration-300 ease-settle hover:bg-shell-line"
        >
          {can("issue:edit") ? "Befunde bearbeiten" : "Befunde ansehen"}
          <ArrowRight aria-hidden className="size-4" />
        </Link>
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 xl:grid-cols-6">
        <BannerFigure label="Geprüfte Datensätze" value={formatCount(metrics.total_records)} />
        <BannerFigure label="Gültig" value={formatCount(metrics.valid_records)} />
        <BannerFigure label="Fehlerhaft" value={formatCount(metrics.invalid_records)} />
        <BannerFigure label="Befunde gesamt" value={formatCount(metrics.issues_total)} />
        <BannerFigure label="Warnungen" value={formatCount(metrics.warnings)} />
        <BannerFigure label="Laufzeit" value={formatDuration(metrics.duration_ms)} />
      </dl>
      {metrics.notes.length > 0 && (
        <ul className="mt-4 list-disc space-y-1 pl-4 text-xs">
          {metrics.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

function BannerFigure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs">{label}</dt>
      <dd className="text-lg font-semibold text-white">{value}</dd>
    </div>
  );
}

interface KpiTileProps {
  label: string;
  value: string;
  unit?: string;
  href: string;
  children: ReactNode;
}

function KpiTile({ label, value, unit, href, children }: KpiTileProps) {
  return (
    <Link
      href={href}
      className="flex flex-col rounded-lg border border-line bg-surface p-4 max-xl:first:col-span-2 transition-colors duration-300 ease-settle hover:border-line-strong"
    >
      <span className="text-ink-soft">{label}</span>
      <span className="mt-1 text-3xl font-semibold tracking-tight">
        {value}
        {unit && <span className="ml-2 text-sm font-normal tracking-normal text-ink-soft">{unit}</span>}
      </span>
      <span className="mt-2 text-xs text-ink-soft">{children}</span>
    </Link>
  );
}

function IssuesByEntity({ metrics }: { metrics: RunMetrics }) {
  const rows = metrics.entities
    .map((entity) => ({ ...entity, total: entity.blocking_issues + entity.warnings }))
    .filter((entity) => entity.total > 0)
    .sort((a, b) => b.total - a.total);
  if (rows.length === 0) return <p className="text-ink-soft">Die Prüfung hat keine Befunde ergeben.</p>;
  return (
    <BarList
      rows={rows.map((entity) => ({
        key: entity.entity_type,
        label: ENTITY_LABELS[entity.entity_type],
        href: `/datenqualitaet?objekttyp=${entity.entity_type}`,
        segments: [
          { label: "Blockierend", value: entity.blocking_issues, color: "bg-critical" },
          { label: "Warnung", value: entity.warnings, color: "bg-warning-fill" },
        ],
      }))}
    />
  );
}

function Progress({ review }: { review: ReviewProgress }) {
  const duplicatesDone = review.duplicates_total - review.duplicates_open;
  return (
    <div className="mt-6">
      <h3 className="mb-3 font-semibold">Bearbeitungsstand</h3>
      <ProgressRow label="Befunde entschieden" done={review.issues_decided} total={review.issues_total} />
      <ProgressRow label="Dubletten entschieden" done={duplicatesDone} total={review.duplicates_total} />
    </div>
  );
}

function ProgressRow({ label, done, total }: { label: string; done: number; total: number }) {
  return (
    <div className="mt-2">
      <p className="mb-1 flex justify-between gap-2">
        <span>{label}</span>
        <span className="tabular-nums">
          {formatCount(done)} von {formatCount(total)}
        </span>
      </p>
      <Meter value={total === 0 ? 0 : (done / total) * 100} />
    </div>
  );
}

function TopIssues({ datasetId }: { datasetId: string }) {
  const can = useCan();
  const issues = useIssues({
    dataset_id: datasetId,
    status: ["open", "in_review"],
    sort: "severity",
    order: "desc",
    page_size: 8,
  });
  return (
    <Panel
      title="Dringendste Befunde"
      description="Offene Befunde mit dem höchsten Schweregrad"
      flush
      actions={
        <Link href="/fehlerbearbeitung" className={TEXT_LINK}>
          {can("issue:edit") ? "Alle bearbeiten" : "Alle ansehen"}
        </Link>
      }
    >
      <QueryView query={issues}>
        {({ items }) =>
          items.length === 0 ? (
            <EmptyState icon={CircleCheck} title="Keine offenen Befunde">
              Alle Befunde der letzten Prüfung sind entschieden oder es gab keine.
            </EmptyState>
          ) : (
            <DataTable
              label="Dringendste Befunde"
              head={
                <>
                  <Th>Schweregrad</Th>
                  <Th>Objekt</Th>
                  <Th>Befund</Th>
                  <Th>Regel</Th>
                </>
              }
            >
              {items.map((issue) => (
                <tr key={issue.id}>
                  <Td>
                    <SeverityBadge value={issue.severity} />
                  </Td>
                  <Td>
                    <Link href={`/fehlerbearbeitung/${issue.id}`} className={TEXT_LINK}>
                      <span className="font-mono">{issue.entity_id}</span>
                    </Link>
                    <span className="block text-xs text-ink-soft">{ENTITY_LABELS_SINGULAR[issue.entity_type]}</span>
                  </Td>
                  <Td className="min-w-64">{issue.description}</Td>
                  <Td className="whitespace-nowrap">{issue.rule_code}</Td>
                </tr>
              ))}
            </DataTable>
          )
        }
      </QueryView>
    </Panel>
  );
}

function Trend({ points }: { points: TrendPoint[] }) {
  const ordered = points.toSorted((a, b) => a.finished_at.localeCompare(b.finished_at));
  const toData = (value: (point: TrendPoint) => number | null) =>
    ordered.map((point) => ({
      id: point.run_id,
      label: `Version ${point.snapshot_version}`,
      finishedAt: point.finished_at,
      value: value(point),
    }));
  return (
    <Panel
      title="Verlauf der Prüfungen"
      description={
        ordered.length < 2 ? "Bisher liegt eine Prüfung vor. Ein Verlauf entsteht ab der zweiten Prüfung." : undefined
      }
    >
      {ordered.length > 0 && (
        <>
          <div className="grid gap-6 sm:grid-cols-2">
            <TrendChart name="Readiness-Score" data={toData((point) => point.score)} format={formatScore} domain={[0, 100]} />
            <TrendChart name="Befunde gesamt" data={toData((point) => point.issues_total)} format={formatCount} />
          </div>
          <details className="mt-3">
            <summary className="font-medium text-accent-strong">Werte als Tabelle</summary>
            <div className="mt-3 -mx-4">
              <DataTable
                label="Verlauf der Prüfungen"
                head={
                  <>
                    <Th>Prüfung</Th>
                    <Th numeric>Score</Th>
                    <Th numeric>Befunde</Th>
                    <Th numeric>Blockierend</Th>
                    <Th numeric>Vollständigkeit</Th>
                  </>
                }
              >
                {ordered.map((point) => (
                  <tr key={point.run_id}>
                    <Td className="whitespace-nowrap">
                      Version {point.snapshot_version}, {formatDateTime(point.finished_at)}
                    </Td>
                    <Td numeric>{formatScore(point.score)}</Td>
                    <Td numeric>{formatCount(point.issues_total)}</Td>
                    <Td numeric>{formatCount(point.blocking_issues)}</Td>
                    <Td numeric>{formatPercent(point.completeness_percent)}</Td>
                  </tr>
                ))}
              </DataTable>
            </div>
          </details>
        </>
      )}
    </Panel>
  );
}

function RecentImports({ datasetId }: { datasetId: string }) {
  const imports = useQuery({
    queryKey: [KEYS.imports, "list", { datasetId, recent: true }],
    queryFn: ({ signal }) =>
      api.get<Page<ImportJobOut>>("/imports", { dataset_id: datasetId, page_size: 5 }, signal),
  });
  return (
    <Panel
      title="Letzte Importe"
      actions={
        <Link href="/datenimport" className={TEXT_LINK}>
          Alle Importe
        </Link>
      }
    >
      <QueryView query={imports}>
        {({ items }) =>
          items.length === 0 ? (
            <p className="text-ink-soft">Zu diesem Datenbestand gibt es keine Importe.</p>
          ) : (
            <ul className="divide-y divide-line">
              {items.map((job) => (
                <li key={job.id} className="py-3 first:pt-0 last:pb-0">
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <Link href={`/datenimport?import=${job.id}`} className={TEXT_LINK}>
                      {IMPORT_SOURCE_LABELS[job.source]} vom {formatDateTime(job.created_at)}
                    </Link>
                    <ImportStatusBadge value={job.status} />
                  </div>
                  <DetailList
                    columns={4}
                    items={[
                      { label: "Zeilen", value: formatCount(job.row_count) },
                      { label: "Gültig", value: formatCount(job.valid_count) },
                      { label: "Abgelehnt", value: formatCount(job.rejected_count) },
                      { label: "Version", value: job.snapshot_version ?? "Keine" },
                    ]}
                  />
                </li>
              ))}
            </ul>
          )
        }
      </QueryView>
    </Panel>
  );
}
