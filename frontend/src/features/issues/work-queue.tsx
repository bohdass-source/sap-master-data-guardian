"use client";

import { Play, UserCheck, Wrench } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import { ErrorNotice, Notice } from "@/components/ui/states";
import { StartAssessmentDialog } from "@/features/assessments/assessment-starter";
import { useRuns } from "@/features/assessments/queries";
import { RunStatusNotice } from "@/features/assessments/run-status-notice";
import { DatasetGate } from "@/features/datasets/dataset-gate";
import { IssueList } from "@/features/issues/issue-list";
import { useIssues } from "@/features/issues/queries";
import { useCan } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { KEYS, RESULT_KEYS, useApiMutation } from "@/lib/api-hooks";
import { countLabel } from "@/lib/format";
import { useUrlState } from "@/lib/url-state";
import type { ApplyResult, AssessmentOut, DatasetOut } from "@/types/api";

export function WorkQueue() {
  return (
    <DatasetGate title="Fehlerbearbeitung">{(dataset) => <WorkQueueContent key={dataset.id} dataset={dataset} />}</DatasetGate>
  );
}

function WorkQueueContent({ dataset }: { dataset: DatasetOut }) {
  const can = useCan();
  const { get, update } = useUrlState();
  const runs = useRuns(dataset.id);
  const latest = runs.data?.items.find((run) => run.status === "completed");
  const [applying, setApplying] = useState(false);
  const [starting, setStarting] = useState(false);
  const [created, setCreated] = useState<ApplyResult | null>(null);
  const mine = get("zugewiesen") === "mir";

  return (
    <>
      <PageHeader
        title="Fehlerbearbeitung"
        description="Befunde der letzten abgeschlossenen Prüfung sichten, korrigieren und entscheiden"
        actions={
          <>
            <Button
              icon={UserCheck}
              aria-pressed={mine}
              variant={mine ? "primary" : "secondary"}
              onClick={() => update({ zugewiesen: mine ? null : "mir", blockierend: null, seite: null })}
            >
              Mir zugewiesen
            </Button>
            {can("correction:apply") && latest && (
              <Button icon={Wrench} onClick={() => setApplying(true)}>
                Bereinigte Version erstellen
              </Button>
            )}
          </>
        }
      />
      <RunStatusNotice run={runs.data?.items[0]} />
      {created && (
        <Notice
          tone="good"
          live
          className="mb-6"
          title={`Version ${created.snapshot_version} wurde mit ${countLabel(created.applied, "Korrektur", "Korrekturen")} erstellt`}
          actions={
            can("assessment:run") && (
              <Button size="sm" variant="primary" icon={Play} onClick={() => setStarting(true)}>
                Bereinigte Version prüfen
              </Button>
            )
          }
        >
          {can("assessment:run")
            ? "Ob die Fehler behoben sind, zeigt erst eine neue Prüfung dieser Version."
            : "Ob die Fehler behoben sind, zeigt erst eine neue Prüfung. Bitten Sie die SAP-Beratung oder die Administration, sie zu starten."}
        </Notice>
      )}
      <Panel title="Arbeitsliste" flush>
        <IssueList datasetId={dataset.id} defaultStatus="in_arbeit" />
      </Panel>
      {latest && (
        <Dialog open={applying} onClose={() => setApplying(false)} title="Bereinigte Version erstellen">
          <ApplyCorrections
            run={latest}
            onClose={() => setApplying(false)}
            onApplied={(result) => {
              setApplying(false);
              setCreated(result);
            }}
          />
        </Dialog>
      )}
      <StartAssessmentDialog
        open={starting}
        onClose={() => setStarting(false)}
        datasetId={dataset.id}
        snapshotId={created?.snapshot_id}
        onStarted={() => {
          setStarting(false);
          setCreated(null);
        }}
      />
    </>
  );
}

interface ApplyCorrectionsProps {
  run: AssessmentOut;
  onClose: () => void;
  onApplied: (result: ApplyResult) => void;
}

function ApplyCorrections({ run, onClose, onApplied }: ApplyCorrectionsProps) {
  const [label, setLabel] = useState("");
  const approved = useIssues({
    dataset_id: run.dataset_id,
    run_id: run.id,
    status: ["approved"],
    page_size: 1,
  });
  const apply = useApiMutation({
    mutationFn: () =>
      api.post<ApplyResult>(`/datasets/${run.dataset_id}/corrections/apply`, {
        snapshot_id: run.snapshot_id,
        label: label.trim(),
      }),
    invalidates: [...RESULT_KEYS, KEYS.records],
    onSuccess: onApplied,
  });

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        apply.mutate();
      }}
      className="space-y-4"
    >
      <p>
        Alle freigegebenen Korrekturvorschläge zu <strong>Version {run.snapshot_version}</strong> werden in eine neue
        Version übernommen.
      </p>
      <ul className="list-disc space-y-1 pl-4 text-ink-soft">
        <li>Version {run.snapshot_version} bleibt unverändert erhalten.</li>
        <li>In SAP wird nichts geändert. Die Anwendung schreibt nie in ein SAP-System.</li>
        <li>Nicht freigegebene Vorschläge bleiben außen vor.</li>
      </ul>
      {approved.data && (
        <p>
          Zur Korrektur freigegeben: <strong>{countLabel(approved.data.total, "Befund", "Befunde")}</strong>. Geändert
          werden nur Datensätze, zu denen es auch einen freigegebenen Korrekturvorschlag gibt.
        </p>
      )}
      <Field label="Bezeichnung (optional)" hint="Zum Beispiel: Adressen bereinigt">
        {(control) => (
          <Input {...control} value={label} maxLength={200} onChange={(event) => setLabel(event.target.value)} />
        )}
      </Field>
      {apply.error && <ErrorNotice error={apply.error} />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={apply.isPending}>
          Version erstellen
        </Button>
      </DialogActions>
    </form>
  );
}
