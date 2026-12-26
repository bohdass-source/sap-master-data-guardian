"use client";

import { Gauge, OctagonAlert, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ReadinessBadge } from "@/components/ui/badge";
import { LinkButton, TEXT_LINK } from "@/components/ui/button";
import { Choice } from "@/components/ui/field";
import { Meter } from "@/components/ui/meter";
import { PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { EmptyState, Notice } from "@/components/ui/states";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tabs } from "@/components/ui/tabs";
import { useRuns } from "@/features/assessments/queries";
import { RunStatusNotice } from "@/features/assessments/run-status-notice";
import { DatasetGate } from "@/features/datasets/dataset-gate";
import { EntityMetricsTable } from "@/features/quality/entity-metrics-table";
import { MappingView } from "@/features/readiness/mapping-view";
import { ProfileView } from "@/features/readiness/profile-view";
import { useReadiness } from "@/features/readiness/queries";
import { formatCount, formatDate, formatDateTime, formatPercent, formatScore } from "@/lib/format";
import { ENTITY_LABELS } from "@/lib/labels";
import { oneOf, useUrlState } from "@/lib/url-state";
import type { DatasetOut, ReadinessOverview, ReadinessReason, ReadinessResult } from "@/types/api";

const VIEWS = [
  { id: "bewertung", label: "Bewertung" },
  { id: "objekttypen", label: "Objekttypen" },
  { id: "profil", label: "Migrationsprofil" },
  { id: "mapping", label: "Mapping" },
] as const;
const VIEW_IDS = VIEWS.map((view) => view.id);

export function ReadinessView() {
  return (
    <DatasetGate title="Migrationsbereitschaft">{(dataset) => <ReadinessContent key={dataset.id} dataset={dataset} />}</DatasetGate>
  );
}

function ReadinessContent({ dataset }: { dataset: DatasetOut }) {
  const { get, update } = useUrlState();
  const view = oneOf(get("ansicht"), VIEW_IDS) || "bewertung";
  const readiness = useReadiness(dataset.id);
  const runs = useRuns(dataset.id);
  return (
    <>
      <PageHeader
        title="Migrationsbereitschaft"
        description="Bewertung nach den Vorgaben des gewählten Migrationsprofils"
      />
      <RunStatusNotice run={runs.data?.items[0]} />
      <QueryView query={readiness} rows={8}>
        {(overview) => (
          <>
            <Tabs
              label="Ansicht der Migrationsbereitschaft"
              items={VIEWS}
              active={view}
              onChange={(next) => update({ ansicht: next === "bewertung" ? null : next })}
            >
              {view === "bewertung" && <Rating overview={overview} />}
              {view === "objekttypen" &&
                (overview.metrics && overview.assessment ? (
                  <Panel title="Kennzahlen je Objekttyp" description="Stand bei Abschluss der Prüfung" flush>
                    <EntityMetricsTable entities={overview.metrics.entities} runId={overview.assessment.id} />
                  </Panel>
                ) : (
                  <NotAssessed />
                ))}
              {view === "profil" && <ProfileView profileId={overview.assessment?.profile_id ?? null} />}
              {view === "mapping" && <MappingView />}
            </Tabs>
            <p className="mt-6 max-w-3xl text-xs text-ink-soft">{overview.disclaimer_de}</p>
          </>
        )}
      </QueryView>
    </>
  );
}

function NotAssessed() {
  return (
    <div className="rounded-lg border border-line bg-surface">
      <EmptyState
        icon={Gauge}
        title="Noch keine Bewertung"
        actions={
          <LinkButton href="/datenqualitaet" variant="primary">
            Zur Datenqualität
          </LinkButton>
        }
      >
        Die Bewertung entsteht aus einer abgeschlossenen Datenqualitätsprüfung.
      </EmptyState>
    </div>
  );
}

function Rating({ overview }: { overview: ReadinessOverview }) {
  const { assessment, at_assessment: atAssessment, after_review: afterReview, review } = overview;
  const [basis, setBasis] = useState<"after" | "at">("after");
  if (!assessment || !atAssessment) return <NotAssessed />;
  const result = basis === "after" && afterReview ? afterReview : atAssessment;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-2">
        <ScoreCard
          title="Bei Prüfung"
          description={`Stand vom ${formatDateTime(assessment.finished_at)}, Version ${assessment.snapshot_version}`}
          result={atAssessment}
        />
        {afterReview && (
          <ScoreCard
            title="Nach Review"
            description={
              review
                ? `${formatCount(review.issues_decided)} von ${formatCount(review.issues_total)} Befunden entschieden`
                : "Mit den heutigen Entscheidungen neu berechnet"
            }
            result={afterReview}
          />
        )}
      </div>
      {afterReview && (
        <fieldset className="flex flex-wrap gap-x-6 gap-y-2">
          <legend className="mb-2 font-semibold">Einzelheiten anzeigen für</legend>
          <Choice
            type="radio"
            name="basis"
            label="Nach Review"
            checked={basis === "after"}
            onChange={() => setBasis("after")}
          />
          <Choice
            type="radio"
            name="basis"
            label="Bei Prüfung"
            checked={basis === "at"}
            onChange={() => setBasis("at")}
          />
        </fieldset>
      )}
      <Reasons result={result} />
      <Components result={result} />
      <p className="text-ink-soft">
        Profil „{assessment.profile_name}“, Stichtag {formatDate(assessment.as_of_date)}.{" "}
        <Link href="/migrationsbereitschaft?ansicht=profil" className={TEXT_LINK}>
          Vorgaben des Profils ansehen
        </Link>
      </p>
    </div>
  );
}

interface ScoreCardProps {
  title: string;
  description: string;
  result: ReadinessResult;
}

function ScoreCard({ title, description, result }: ScoreCardProps) {
  return (
    <Panel title={title} description={description}>
      <p className="text-4xl font-semibold tracking-tight">
        {formatScore(result.score)}
        <span className="ml-2 text-sm font-normal tracking-normal text-ink-soft">von 100</span>
      </p>
      {result.score !== null && <Meter value={result.score} className="mt-3" />}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
        <ReadinessBadge value={result.status} />
        <span className="text-ink-soft">
          Offene blockierende Befunde: <strong className="text-ink">{formatCount(result.open_blocking_issues)}</strong>
        </span>
      </div>
    </Panel>
  );
}

function Reasons({ result }: { result: ReadinessResult }) {
  const blocking = result.reasons.filter((reason) => reason.blocking);
  const warnings = result.reasons.filter((reason) => !reason.blocking);
  return (
    <Panel title="Gründe für die Bewertung">
      {result.missing_entities.length > 0 && (
        <Notice tone="warning" className="mb-4" title="Fehlende Objekttypen">
          Das Profil verlangt Daten zu: {result.missing_entities.map((type) => ENTITY_LABELS[type]).join(", ")}.
        </Notice>
      )}
      {result.reasons.length === 0 ? (
        <p className="text-ink-soft">Es liegen keine Gründe gegen eine technische Prüfung vor.</p>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
          <ReasonList title="Blockierend" reasons={blocking} empty="Keine blockierenden Gründe" />
          <ReasonList title="Warnungen" reasons={warnings} empty="Keine Warnungen" />
        </div>
      )}
    </Panel>
  );
}

function ReasonList({ title, reasons, empty }: { title: string; reasons: ReadinessReason[]; empty: string }) {
  return (
    <div>
      <h3 className="mb-2 font-semibold">
        {title} ({formatCount(reasons.length)})
      </h3>
      {reasons.length === 0 ? (
        <p className="text-ink-soft">{empty}</p>
      ) : (
        <ul className="space-y-2">
          {reasons.map((reason) => {
            const Icon = reason.blocking ? OctagonAlert : TriangleAlert;
            return (
              <li key={`${reason.code}-${reason.message_de}`} className="flex gap-2">
                <Icon
                  aria-hidden
                  className={`mt-0.5 size-4 shrink-0 ${reason.blocking ? "text-critical" : "text-medium"}`}
                />
                {reason.message_de}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function Components({ result }: { result: ReadinessResult }) {
  return (
    <Panel
      title="Berechnung des Scores"
      description="Die Gewichte sind Beispielwerte dieser Anwendung und kein offizielles Verfahren von SAP."
      flush
    >
      <DataTable
        label="Bestandteile des Scores"
        head={
          <>
            <Th>Bestandteil</Th>
            <Th numeric>Gewicht</Th>
            <Th numeric>Wert</Th>
            <Th numeric>Beitrag</Th>
            <Th numeric>Betroffen</Th>
            <Th numeric>Geprüft</Th>
            <Th>Erklärung</Th>
          </>
        }
      >
        {result.components.map((component) => (
          <tr key={component.key}>
            <Td className="min-w-40 font-medium">{component.label_de}</Td>
            <Td numeric>{formatPercent(component.weight * 100)}</Td>
            <Td numeric>{component.value === null ? "Nicht geprüft" : formatScore(component.value)}</Td>
            <Td numeric>{formatScore(component.contribution)}</Td>
            <Td numeric>{formatCount(component.affected)}</Td>
            <Td numeric>{formatCount(component.checked)}</Td>
            <Td className="min-w-72 text-ink-soft">{component.explanation_de}</Td>
          </tr>
        ))}
        <tr className="font-semibold">
          <Td>Score</Td>
          <Td numeric />
          <Td numeric />
          <Td numeric>{formatScore(result.score)}</Td>
          <Td colSpan={3} />
        </tr>
      </DataTable>
      <div className="border-t border-line p-4">
        <p className="text-xs text-ink-soft">Rechenweg</p>
        <p className="mt-1 wrap-anywhere tabular-nums">{result.formula_de}</p>
      </div>
    </Panel>
  );
}
