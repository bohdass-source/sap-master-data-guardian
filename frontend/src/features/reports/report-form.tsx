"use client";

import { FilePlus2 } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { Choice } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { ErrorNotice, Notice } from "@/components/ui/states";
import { useRuns } from "@/features/assessments/queries";
import { useDatasetDetail } from "@/features/datasets/queries";
import { FilterSelect } from "@/features/issues/issue-list";
import { useMappings } from "@/features/readiness/queries";
import { useCan } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { formatDateTime } from "@/lib/format";
import { ENTITY_LABELS, REPORT_FORMAT_LABELS, REPORT_TYPE_LABELS, SNAPSHOT_KIND_LABELS } from "@/lib/labels";
import { oneOf } from "@/lib/url-state";
import {
  type DatasetOut,
  ENTITY_TYPES,
  type EntityType,
  REPORT_FORMATS,
  REPORT_TYPES,
  type ReportFormat,
  type ReportOut,
  type ReportRequest,
  type ReportType,
} from "@/types/api";

const DESCRIPTIONS: Record<ReportType, string> = {
  data_quality_report: "Kennzahlen, Bewertung und Ergebnisse aller Regeln einer Prüfung",
  issues_report: "Liste der Befunde einer Prüfung mit Status und Maßnahme",
  mapping_report: "Zuordnung der Quellfelder zu den Zielfeldern Ihres Projekts",
  data_export: "Datensätze einer Version je Objekttyp",
};

/** Data exports have no HTML version. */
const formatsFor = (type: ReportType) =>
  REPORT_FORMATS.filter((format) => type !== "data_export" || format !== "html");

export function ReportForm({ dataset }: { dataset: DatasetOut }) {
  const can = useCan();
  const detail = useDatasetDetail(dataset.id);
  const runs = useRuns(dataset.id);
  const mappings = useMappings();
  const [type, setType] = useState<ReportType>("data_quality_report");
  const [format, setFormat] = useState<ReportFormat>("html");
  const [runChoice, setRunChoice] = useState("");
  const [snapshotChoice, setSnapshotChoice] = useState("");
  const [mappingChoice, setMappingChoice] = useState("");
  const [onlyOpen, setOnlyOpen] = useState(false);
  const [includePii, setIncludePii] = useState(false);
  const [entityTypes, setEntityTypes] = useState<EntityType[]>([...ENTITY_TYPES]);

  const completed = runs.data?.items.filter((run) => run.status === "completed") ?? [];
  const snapshots = detail.data?.snapshots.toSorted((a, b) => b.version - a.version) ?? [];
  const runId = runChoice || completed[0]?.id;
  const snapshotId = snapshotChoice || snapshots[0]?.id;
  const mappingId = mappingChoice || mappings.data?.[0]?.id;
  const usesRun = type === "data_quality_report" || type === "issues_report";
  const isExport = type === "data_export";

  const generate = useApiMutation({
    mutationFn: (payload: ReportRequest) => api.post<ReportOut>("/reports/generate", payload),
    invalidates: [KEYS.reports],
    success: (report) => `Der Bericht „${report.filename}“ wurde erstellt.`,
  });
  const error = generate.error ?? detail.error ?? runs.error ?? mappings.error;
  const ready = usesRun
    ? runId !== undefined
    : snapshotId !== undefined && (isExport ? entityTypes.length > 0 : mappingId !== undefined);

  function changeType(value: string) {
    const next = oneOf(value, REPORT_TYPES);
    if (!next) return;
    setType(next);
    if (!formatsFor(next).includes(format)) setFormat("xlsx");
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    generate.mutate({
      report_type: type,
      report_format: format,
      ...(usesRun ? { run_id: runId } : { snapshot_id: snapshotId }),
      ...(type === "issues_report" && { only_open: onlyOpen }),
      ...(type === "mapping_report" && { mapping_profile_id: mappingId }),
      ...(isExport && { entity_types: entityTypes, include_pii: includePii }),
    });
  }

  return (
    <Panel title="Neuer Bericht" description={DESCRIPTIONS[type]}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-4 md:grid-cols-3">
          <FilterSelect
            label="Berichtsart"
            value={type}
            onChange={changeType}
            options={REPORT_TYPES.map((item) => [item, REPORT_TYPE_LABELS[item]])}
          />
          <FilterSelect
            label="Format"
            value={format}
            onChange={(value) => setFormat(oneOf(value, REPORT_FORMATS) || format)}
            options={formatsFor(type).map((item) => [item, REPORT_FORMAT_LABELS[item]])}
          />
          {usesRun ? (
            <FilterSelect
              label="Prüfung"
              value={runId ?? ""}
              onChange={setRunChoice}
              options={
                completed.length > 0
                  ? completed.map((run) => [
                      run.id,
                      `Version ${run.snapshot_version}, ${formatDateTime(run.finished_at)}`,
                    ])
                  : [["", "Keine abgeschlossene Prüfung"]]
              }
            />
          ) : (
            <FilterSelect
              label="Version"
              value={snapshotId ?? ""}
              onChange={setSnapshotChoice}
              options={
                snapshots.length > 0
                  ? snapshots.map((item) => [item.id, `Version ${item.version} (${SNAPSHOT_KIND_LABELS[item.kind]})`])
                  : [["", "Keine Version vorhanden"]]
              }
            />
          )}
          {type === "mapping_report" && mappings.data && (
            <FilterSelect
              label="Mapping-Profil"
              value={mappingId ?? ""}
              onChange={setMappingChoice}
              options={mappings.data.map((item) => [item.id, item.name_de])}
            />
          )}
        </div>
        {type === "issues_report" && (
          <Choice
            label="Nur offene Befunde"
            hint="Befunde mit dem Status Offen oder In Prüfung"
            checked={onlyOpen}
            onChange={(event) => setOnlyOpen(event.target.checked)}
          />
        )}
        {isExport && (
          <>
            <fieldset>
              <legend className="mb-2 font-medium">Objekttypen im Export</legend>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {ENTITY_TYPES.map((item) => (
                  <Choice
                    key={item}
                    label={ENTITY_LABELS[item]}
                    checked={entityTypes.includes(item)}
                    onChange={(event) =>
                      setEntityTypes(
                        event.target.checked ? [...entityTypes, item] : entityTypes.filter((other) => other !== item),
                      )
                    }
                  />
                ))}
              </div>
            </fieldset>
            {can("pii:read") && (
              <Choice
                label="Personenbezogene Daten unmaskiert ausgeben"
                hint="Nur mit fachlichem Grund. Der Export wird protokolliert."
                checked={includePii}
                onChange={(event) => setIncludePii(event.target.checked)}
              />
            )}
          </>
        )}
        {usesRun && runs.data && completed.length === 0 && (
          <Notice title="Noch keine abgeschlossene Prüfung">
            Dieser Bericht braucht eine abgeschlossene Prüfung. Starten Sie sie unter Datenqualität.
          </Notice>
        )}
        {error && <ErrorNotice error={error} />}
        <Button type="submit" variant="primary" icon={FilePlus2} pending={generate.isPending} disabled={!ready}>
          Bericht erstellen
        </Button>
      </form>
    </Panel>
  );
}
