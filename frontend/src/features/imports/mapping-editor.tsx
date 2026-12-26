"use client";

import { type SubmitEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { DialogActions } from "@/components/ui/dialog";
import { Field, Select } from "@/components/ui/field";
import { QueryView } from "@/components/ui/query-view";
import { ErrorNotice } from "@/components/ui/states";
import { useCatalog } from "@/features/datasets/queries";
import { api } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { oneOf } from "@/lib/url-state";
import {
  type CatalogEntity,
  ENTITY_TYPES,
  type EntityType,
  type ImportFileOut,
  type ImportJobOut,
  type MappingUpdate,
} from "@/types/api";

interface MappingEditorProps {
  importId: string;
  file: ImportFileOut;
  onClose: () => void;
}

export function MappingEditor(props: MappingEditorProps) {
  const catalog = useCatalog();
  return <QueryView query={catalog}>{(entities) => <MappingForm {...props} entities={entities} />}</QueryView>;
}

type Mapping = Record<string, string | null>;

/** Starting point for a newly chosen entity type: columns that carry the field name or its label. */
function suggestMapping(entity: CatalogEntity, columns: string[]): Mapping {
  const normalize = (text: string) => text.trim().toLowerCase();
  return Object.fromEntries(
    entity.fields.map((field) => [
      field.name,
      columns.find((column) => [field.name, field.label].map(normalize).includes(normalize(column))) ?? null,
    ]),
  );
}

function MappingForm({ importId, file, entities, onClose }: MappingEditorProps & { entities: CatalogEntity[] }) {
  const [entityType, setEntityType] = useState<EntityType | "">(file.entity_type ?? "");
  const [mapping, setMapping] = useState<Mapping>(file.column_mapping);
  const entity = entities.find((item) => item.type === entityType);

  const save = useApiMutation({
    mutationFn: (payload: MappingUpdate) =>
      api.put<ImportJobOut>(`/imports/${importId}/files/${file.id}/mapping`, payload),
    invalidates: [KEYS.imports],
    success: "Die Zuordnung wurde gespeichert und die Datei erneut geprüft.",
    onSuccess: onClose,
  });

  function changeType(value: string) {
    const next = entities.find((item) => item.type === value);
    setEntityType(oneOf(value, ENTITY_TYPES));
    setMapping(next ? suggestMapping(next, file.source_columns) : {});
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (entity) save.mutate({ entity_type: entity.type, column_mapping: mapping });
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Objekttyp der Datei">
        {(control) => (
          <Select {...control} value={entityType} onChange={(event) => changeType(event.target.value)}>
            <option value="">Bitte wählen</option>
            {entities.map((item) => (
              <option key={item.type} value={item.type}>
                {item.label_plural}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {entity && (
        <fieldset>
          <legend className="mb-2 font-semibold">Spalte je Zielfeld</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            {entity.fields.map((field) => (
              <Field key={field.name} label={field.is_key ? `${field.label} (Schlüssel)` : field.label}>
                {(control) => (
                  <Select
                    {...control}
                    value={mapping[field.name] ?? ""}
                    onChange={(event) => setMapping({ ...mapping, [field.name]: event.target.value || null })}
                  >
                    <option value="">Nicht zugeordnet</option>
                    {file.source_columns.map((column) => (
                      <option key={column} value={column}>
                        {column}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            ))}
          </div>
        </fieldset>
      )}
      {save.error && <ErrorNotice error={save.error} />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={save.isPending} disabled={!entity}>
          Zuordnung speichern
        </Button>
      </DialogActions>
    </form>
  );
}
