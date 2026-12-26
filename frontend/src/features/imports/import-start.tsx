"use client";

import { DatabaseZap, FileSpreadsheet, FileUp, Trash2 } from "lucide-react";
import { type DragEvent, type SubmitEvent, useId, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Choice, Field, Input, Select } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { ErrorNotice } from "@/components/ui/states";
import { useDatasetSelection } from "@/features/datasets/dataset-context";
import { useImportSources } from "@/features/imports/queries";
import { api } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { cn } from "@/lib/cn";
import { formatBytes } from "@/lib/format";
import { ENTITY_LABELS } from "@/lib/labels";
import { type AdapterImportRequest, ENTITY_TYPES, type ImportJobOut, type ImportSourceInfo } from "@/types/api";

const ACCEPT = ".csv,.xlsx,.json";
const AUTO = "auto";
const INVALIDATES = [KEYS.imports, KEYS.datasets] as const;

interface SelectedFile {
  id: number;
  file: File;
  entityType: string;
}

type Target = { dataset_id: string } | { dataset_name: string };

export function ImportStart({ onStaged }: { onStaged: (job: ImportJobOut) => void }) {
  const { datasets, current } = useDatasetSelection();
  const [mode, setMode] = useState<"new" | "existing">("new");
  const [name, setName] = useState("");
  const [existingId, setExistingId] = useState("");
  const [nameMissing, setNameMissing] = useState(false);
  const selectedId = existingId || current?.id || "";

  /** Null when the name is missing; the field then shows why. */
  function target(): Target | null {
    if (mode === "existing" && selectedId) return { dataset_id: selectedId };
    if (name.trim()) return { dataset_name: name.trim() };
    setNameMissing(true);
    return null;
  }

  return (
    <>
      <Panel title="1. Ziel wählen" description="Jeder übernommene Import erzeugt eine neue Version des Datenbestands.">
        <fieldset>
          <legend className="sr-only">Ziel des Imports</legend>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-3">
              <Choice
                type="radio"
                name="target"
                label="Neuer Datenbestand"
                checked={mode === "new"}
                onChange={() => setMode("new")}
              />
              {mode === "new" && (
                <Field
                  label="Name des Datenbestands"
                  error={nameMissing && !name.trim() ? "Bitte geben Sie einen Namen ein." : null}
                >
                  {(control) => (
                    <Input
                      {...control}
                      value={name}
                      maxLength={160}
                      placeholder="Stammdaten Netzgebiet Nord"
                      onChange={(event) => setName(event.target.value)}
                    />
                  )}
                </Field>
              )}
            </div>
            <div className="space-y-3">
              <Choice
                type="radio"
                name="target"
                label="Vorhandener Datenbestand"
                checked={mode === "existing"}
                disabled={datasets.length === 0}
                onChange={() => setMode("existing")}
              />
              {mode === "existing" && (
                <Field label="Datenbestand auswählen">
                  {(control) => (
                    <Select {...control} value={selectedId} onChange={(event) => setExistingId(event.target.value)}>
                      {datasets.map((dataset) => (
                        <option key={dataset.id} value={dataset.id}>
                          {dataset.name}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
              )}
            </div>
          </div>
        </fieldset>
      </Panel>
      <div className="grid gap-6 xl:grid-cols-2 xl:items-start">
        <UploadPanel target={target} onStaged={onStaged} />
        <SourcesPanel target={target} onStaged={onStaged} />
      </div>
    </>
  );
}

interface StartPanelProps {
  target: () => Target | null;
  onStaged: (job: ImportJobOut) => void;
}

function UploadPanel({ target, onStaged }: StartPanelProps) {
  const [files, setFiles] = useState<SelectedFile[]>([]);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const nextId = useRef(0);
  const inputId = useId();

  const upload = useApiMutation({
    mutationFn: (form: FormData) => api.post<ImportJobOut>("/imports", form),
    invalidates: INVALIDATES,
    success: "Die Dateien wurden geladen und geprüft.",
    onSuccess: onStaged,
  });

  function add(list: FileList) {
    const added = Array.from(list, (file) => ({ id: nextId.current++, file, entityType: AUTO }));
    setFiles((present) => [...present, ...added]);
    upload.reset();
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    add(event.dataTransfer.files);
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    const destination = target();
    if (!destination || files.length === 0) return;
    const form = new FormData();
    for (const [key, value] of Object.entries(destination)) form.append(key, value);
    for (const { file, entityType } of files) {
      form.append("files", file);
      form.append("entity_types", entityType);
    }
    upload.mutate(form);
  }

  return (
    <Panel title="2a. Dateien hochladen" description="CSV, Excel (XLSX) oder JSON, mehrere Dateien gleichzeitig möglich">
      <form onSubmit={submit} className="space-y-4">
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            "flex flex-col items-center gap-3 rounded-md border border-dashed p-6 text-center transition-colors duration-300 ease-settle",
            dragging ? "border-accent bg-accent-soft" : "border-line-strong bg-canvas",
          )}
        >
          <FileUp aria-hidden className="size-6 text-ink-soft" />
          <p className="text-ink-soft">Dateien hierher ziehen oder auswählen</p>
          <label htmlFor={inputId} className="sr-only">
            Dateien auswählen
          </label>
          <input
            ref={input}
            id={inputId}
            type="file"
            multiple
            accept={ACCEPT}
            className="sr-only"
            tabIndex={-1}
            onChange={(event) => {
              if (event.target.files) add(event.target.files);
              // Allows choosing the same file again after it was removed.
              event.target.value = "";
            }}
          />
          <Button onClick={() => input.current?.click()}>Dateien durchsuchen</Button>
        </div>
        {files.length > 0 && (
          <ul aria-label="Ausgewählte Dateien" className="divide-y divide-line rounded-md border border-line">
            {files.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center gap-3 p-3">
                <FileSpreadsheet aria-hidden className="size-4 shrink-0 text-ink-soft" />
                <div className="min-w-32 flex-1">
                  <p className="font-medium wrap-anywhere">{item.file.name}</p>
                  <p className="text-xs text-ink-soft">{formatBytes(item.file.size)}</p>
                </div>
                <div className="flex w-full items-center gap-2 sm:w-auto">
                  <Select
                    aria-label={`Objekttyp für ${item.file.name}`}
                    value={item.entityType}
                    onChange={(event) => {
                      const entityType = event.target.value;
                      setFiles((present) => present.map((other) => (other.id === item.id ? { ...other, entityType } : other)));
                    }}
                    className="sm:w-52"
                  >
                    <option value={AUTO}>Automatisch erkennen</option>
                    {ENTITY_TYPES.map((type) => (
                      <option key={type} value={type}>
                        {ENTITY_LABELS[type]}
                      </option>
                    ))}
                  </Select>
                  <Button
                    variant="ghost"
                    icon={Trash2}
                    aria-label={`${item.file.name} entfernen`}
                    onClick={() => setFiles((present) => present.filter((other) => other.id !== item.id))}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
        {upload.error && <ErrorNotice error={upload.error} />}
        <Button type="submit" variant="primary" pending={upload.isPending} disabled={files.length === 0}>
          Dateien prüfen
        </Button>
        {upload.isPending && (
          <p role="status" className="text-ink-soft">
            Die Dateien werden übertragen und geprüft. Das kann bei großen Dateien etwas dauern.
          </p>
        )}
      </form>
    </Panel>
  );
}

function SourcesPanel({ target, onStaged }: StartPanelProps) {
  const sources = useImportSources();
  const load = useApiMutation({
    mutationFn: (payload: AdapterImportRequest) => api.post<ImportJobOut>("/imports/from-source", payload),
    invalidates: INVALIDATES,
    success: "Die Daten wurden geladen und geprüft.",
    onSuccess: onStaged,
  });

  function start(source: ImportSourceInfo["source"]) {
    const destination = target();
    if (destination) load.mutate({ source, ...destination });
  }

  return (
    <Panel title="2b. Ohne Datei laden" description="Beispieldaten und angebundene Quellen, ausschließlich lesend">
      {load.error && <ErrorNotice error={load.error} className="mb-4" />}
      <QueryView query={sources}>
        {(items) => (
          <ul className="divide-y divide-line">
            {items.map((item) => (
              <li key={item.source} className="flex flex-wrap items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0 flex-1 basis-60">
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {item.label}
                    {!item.available && <Badge>Nicht verfügbar</Badge>}
                  </p>
                  <p className="text-ink-soft">{item.description}</p>
                  {!item.available && item.reason && <p className="mt-1 text-ink-soft">Grund: {item.reason}</p>}
                </div>
                {item.available && (
                  <Button
                    icon={DatabaseZap}
                    aria-label={`${item.label} laden`}
                    pending={load.isPending && load.variables.source === item.source}
                    disabled={load.isPending}
                    onClick={() => start(item.source)}
                  >
                    Laden
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </QueryView>
    </Panel>
  );
}
