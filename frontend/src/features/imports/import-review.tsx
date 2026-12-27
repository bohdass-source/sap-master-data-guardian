"use client";

import { ArrowLeft, Columns3Cog, Download } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type SubmitEvent, useState } from "react";
import { Badge, ImportStatusBadge } from "@/components/ui/badge";
import { Button, LinkButton, TEXT_LINK } from "@/components/ui/button";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Choice, Field, Input } from "@/components/ui/field";
import { DetailList, PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { ErrorNotice, Notice } from "@/components/ui/states";
import { AssessmentStarter } from "@/features/assessments/assessment-starter";
import { rememberDataset } from "@/features/datasets/dataset-context";
import { MappingEditor } from "@/features/imports/mapping-editor";
import { useImport } from "@/features/imports/queries";
import { StagedRows } from "@/features/imports/staged-rows";
import { useCan } from "@/features/session/session";
import { api, downloadFile } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { countLabel, formatBytes, formatCount, formatDateTime } from "@/lib/format";
import { ENTITY_LABELS, IMPORT_SOURCE_LABELS } from "@/lib/labels";
import type { CommitRequest, ImportFileOut, ImportJobOut } from "@/types/api";

const INVALIDATES = [KEYS.imports, KEYS.datasets, KEYS.dashboard] as const;

export function ImportReview({ importId }: { importId: string }) {
  const job = useImport(importId);
  return (
    <>
      <Link href="/datenimport" className={`${TEXT_LINK} mb-4 inline-flex items-center gap-1`}>
        <ArrowLeft aria-hidden className="size-4" />
        Zu allen Importen
      </Link>
      <QueryView query={job} rows={8}>
        {(data) => <JobContent job={data} />}
      </QueryView>
    </>
  );
}

function JobContent({ job }: { job: ImportJobOut }) {
  const can = useCan();
  const mayDecide = can("dataset:import") && (job.status === "staged" || job.status === "invalid");
  // Discarding deletes the staged rows, so neither rows nor a report about them exist any more.
  const hasErrors = job.status !== "discarded" && (job.rejected_count > 0 || job.files.some((file) => file.file_errors.length > 0));
  const errorReport = useApiMutation({
    mutationFn: () => downloadFile(`/imports/${job.id}/errors.csv`, "fehlerbericht.csv"),
    success: (name) => `Der Fehlerbericht „${name}“ wurde heruntergeladen.`,
  });

  return (
    <>
      <PageHeader
        title={`Import in „${job.dataset_name}“`}
        description={`${IMPORT_SOURCE_LABELS[job.source]}, erstellt am ${formatDateTime(job.created_at)} von ${job.created_by.display_name}`}
        actions={
          hasErrors && (
            <Button icon={Download} pending={errorReport.isPending} onClick={() => errorReport.mutate()}>
              Fehlerbericht herunterladen
            </Button>
          )
        }
      />
      <div className="space-y-6">
        {errorReport.error && <ErrorNotice error={errorReport.error} />}
        <Panel title="Prüfergebnis" actions={<ImportStatusBadge value={job.status} />}>
          <DetailList
            columns={4}
            items={[
              { label: "Dateien", value: formatCount(job.files.length) },
              { label: "Zeilen gesamt", value: formatCount(job.row_count) },
              { label: "Gültige Zeilen", value: formatCount(job.valid_count) },
              { label: "Abgelehnte Zeilen", value: formatCount(job.rejected_count) },
            ]}
          />
        </Panel>
        {job.status === "committed" && <CommittedNotice job={job} />}
        {job.status === "discarded" && (
          <Notice title="Dieser Import wurde verworfen">
            Der Datenbestand blieb unverändert. Die eingelesenen Zeilen und ihr Fehlerbericht wurden gelöscht. Die Dateien
            können Sie erneut hochladen.
          </Notice>
        )}
        {job.status === "invalid" && (
          <Notice tone="error" title="Der Import kann so nicht übernommen werden">
            Mindestens eine Datei hat Fehler. Passen Sie die Spaltenzuordnung an oder verwerfen Sie den Import und laden
            Sie korrigierte Dateien hoch.
          </Notice>
        )}
        {mayDecide && <Decision job={job} />}
        <section aria-label="Dateien des Imports" className="space-y-4">
          <h2 className="text-base font-semibold">Dateien</h2>
          {job.files.map((file) => (
            <FileCard key={file.id} job={job} file={file} editable={mayDecide} />
          ))}
        </section>
      </div>
    </>
  );
}

function CommittedNotice({ job }: { job: ImportJobOut }) {
  const can = useCan();
  const router = useRouter();
  return (
    <Panel
      title={`Import als Version ${job.snapshot_version} übernommen`}
      description={`${countLabel(job.valid_count, "Zeile ist", "Zeilen sind")} jetzt Teil von „${job.dataset_name}“. Ihn sehen nur Personen mit Zugriff.`}
      actions={<LinkButton href={`/datensaetze/${job.dataset_id}`}>Datensätze und Zugriff</LinkButton>}
    >
      {can("assessment:run") ? (
        <AssessmentStarter
          datasetId={job.dataset_id}
          snapshotId={job.snapshot_id ?? undefined}
          onStarted={() => {
            rememberDataset(job.dataset_id);
            router.push("/");
          }}
        />
      ) : (
        <p>
          Als Nächstes folgt die Datenqualitätsprüfung. Ihre Rolle kann sie nicht starten, bitte wenden Sie sich an die
          SAP-Beratung oder die Administration.
        </p>
      )}
    </Panel>
  );
}

function Decision({ job }: { job: ImportJobOut }) {
  const [label, setLabel] = useState("");
  const [accepted, setAccepted] = useState(false);
  const [discarding, setDiscarding] = useState(false);
  const commit = useApiMutation({
    mutationFn: (payload: CommitRequest) => api.post<ImportJobOut>(`/imports/${job.id}/commit`, payload),
    invalidates: INVALIDATES,
    success: (result) => `Der Import wurde als Version ${result.snapshot_version} übernommen.`,
    onSuccess: () => rememberDataset(job.dataset_id),
  });
  const discard = useApiMutation({
    mutationFn: () => api.post<ImportJobOut>(`/imports/${job.id}/discard`),
    invalidates: INVALIDATES,
    success: "Der Import wurde verworfen.",
    onSuccess: () => setDiscarding(false),
  });
  const committable = job.status === "staged" && job.valid_count > 0;
  const needsConsent = job.rejected_count > 0;

  function submit(event: SubmitEvent) {
    event.preventDefault();
    commit.mutate({ accept_rejected: accepted, label: label.trim() });
  }

  return (
    <Panel title="Entscheidung" description="Erst mit der Übernahme entsteht eine neue Version des Datenbestands.">
      <form onSubmit={submit} className="space-y-4">
        {committable && (
          <>
            <Field label="Bezeichnung der Version (optional)" className="max-w-lg">
              {(control) => (
                <Input {...control} value={label} maxLength={200} onChange={(event) => setLabel(event.target.value)} />
              )}
            </Field>
            {needsConsent && (
              <Choice
                label="Nur die gültigen Zeilen übernehmen"
                hint={`${countLabel(job.rejected_count, "abgelehnte Zeile bleibt", "abgelehnte Zeilen bleiben")} ausgeschlossen. Verweise auf diese Datensätze können danach als Fehler erscheinen.`}
                checked={accepted}
                onChange={(event) => setAccepted(event.target.checked)}
              />
            )}
          </>
        )}
        {commit.error && <ErrorNotice error={commit.error} />}
        <div className="flex flex-wrap gap-2">
          {committable && (
            <Button type="submit" variant="primary" pending={commit.isPending} disabled={needsConsent && !accepted}>
              Import übernehmen
            </Button>
          )}
          <Button
            onClick={() => {
              discard.reset();
              setDiscarding(true);
            }}
          >
            Import verwerfen
          </Button>
        </div>
      </form>
      <ConfirmDialog
        open={discarding}
        onClose={() => setDiscarding(false)}
        title="Import verwerfen"
        confirmLabel="Endgültig verwerfen"
        danger
        pending={discard.isPending}
        error={discard.error}
        onConfirm={() => discard.mutate()}
      >
        <p>
          Die geprüften Zeilen werden nicht übernommen. Dieser Schritt lässt sich nicht rückgängig machen. Der
          Datenbestand selbst bleibt unverändert.
        </p>
      </ConfirmDialog>
    </Panel>
  );
}

/** These do not prevent the import of the other tables. */
const NOTE_CODES: readonly string[] = ["sheet_ignored", "source_empty"];

function FileCard({ job, file, editable }: { job: ImportJobOut; file: ImportFileOut; editable: boolean }) {
  const [mapping, setMapping] = useState(false);
  const [showRows, setShowRows] = useState(false);
  const onlyNotes = file.file_errors.every((error) => NOTE_CODES.includes(error.code));
  return (
    <article aria-label={file.filename} className="min-w-0 overflow-hidden rounded-lg border border-line bg-surface">
      <div className="p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="font-semibold wrap-anywhere">{file.filename}</h3>
            <p className="text-xs text-ink-soft">
              {file.entity_type ? ENTITY_LABELS[file.entity_type] : "Objekttyp nicht erkannt"},{" "}
              {file.file_format === "adapter" ? "Datenquelle" : file.file_format.toUpperCase()}, {formatBytes(file.size_bytes)}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="good">{formatCount(file.valid_count)} gültig</Badge>
            {file.rejected_count > 0 && <Badge tone="high">{formatCount(file.rejected_count)} abgelehnt</Badge>}
          </div>
        </div>
        {file.file_errors.length > 0 && (
          <Notice
            tone={onlyNotes ? "info" : "error"}
            title={onlyNotes ? "Hinweis zur Datei" : "Fehler in der Datei"}
            className="mt-3"
          >
            <ul className="list-disc pl-4">
              {file.file_errors.map((error) => (
                <li key={`${error.code}-${error.message_de}`}>{error.message_de}</li>
              ))}
            </ul>
          </Notice>
        )}
        {file.unmapped_columns.length > 0 && (
          <p className="mt-3 text-ink-soft">
            Nicht verwendete Spalten: <span className="font-mono text-xs">{file.unmapped_columns.join(", ")}</span>
          </p>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          {job.status !== "discarded" && (
            <Button
              size="sm"
              aria-expanded={showRows}
              aria-label={`Zeilen von ${file.filename} ${showRows ? "ausblenden" : "anzeigen"}`}
              onClick={() => setShowRows(!showRows)}
            >
              {showRows ? "Zeilen ausblenden" : "Zeilen anzeigen"}
            </Button>
          )}
          {editable && file.source_columns.length > 0 && (
            <Button
              size="sm"
              icon={Columns3Cog}
              aria-label={`Spalten von ${file.filename} zuordnen`}
              onClick={() => setMapping(true)}
            >
              Spalten zuordnen
            </Button>
          )}
        </div>
      </div>
      {showRows && job.status !== "discarded" && <StagedRows importId={job.id} file={file} />}
      <Dialog open={mapping} onClose={() => setMapping(false)} title={`Spalten zuordnen: ${file.filename}`} wide>
        <MappingEditor importId={job.id} file={file} onClose={() => setMapping(false)} />
      </Dialog>
    </article>
  );
}
