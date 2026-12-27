"use client";

import { type SubmitEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { DialogActions } from "@/components/ui/dialog";
import { Choice, Field, Input, Select, Textarea } from "@/components/ui/field";
import { ErrorNotice } from "@/components/ui/states";
import { useCatalog } from "@/features/datasets/queries";
import { formatFieldValue } from "@/features/records/record-fields";
import type { ApiError } from "@/lib/api-client";
import { ENTITY_LABELS_SINGULAR } from "@/lib/labels";
import type { CatalogField, EntityType, MasterRecord, ProposalCreate } from "@/types/api";

interface ProposalFormProps {
  entityType: EntityType;
  entityId: string;
  version: number;
  /** Shows the present value of the chosen field. */
  record: MasterRecord | null;
  initialField?: string | null;
  pending: boolean;
  error: ApiError | null;
  onSubmit: (payload: ProposalCreate) => void;
  onClose: () => void;
}

/** New value for one field of a record, with a reason. Used with and without a finding. */
export function ProposalForm({
  entityType,
  entityId,
  version,
  record,
  initialField,
  pending,
  error,
  onSubmit,
  onClose,
}: ProposalFormProps) {
  const catalog = useCatalog();
  const fields = (catalog.data?.find((entity) => entity.type === entityType)?.fields ?? []).filter(
    (field) => !field.is_key,
  );
  const [fieldName, setFieldName] = useState(initialField ?? "");
  const [value, setValue] = useState("");
  const [clear, setClear] = useState(false);
  const [reason, setReason] = useState("");
  const [checked, setChecked] = useState(false);
  const field = fields.find((item) => item.name === fieldName);

  const failure = error ?? catalog.error;

  function submit(event: SubmitEvent) {
    event.preventDefault();
    setChecked(true);
    if (!field || (!clear && !value.trim()) || !reason.trim()) return;
    onSubmit({ field: field.name, new_value: clear ? null : value.trim(), reason: reason.trim() });
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <p className="text-ink-soft">
        {ENTITY_LABELS_SINGULAR[entityType]} <span className="font-mono">{entityId}</span>, Version {version}
      </p>
      <Field label="Zu änderndes Feld" error={checked && !field ? "Bitte wählen Sie ein Feld." : null}>
        {(control) => (
          <Select
            {...control}
            value={field ? fieldName : ""}
            onChange={(event) => {
              setFieldName(event.target.value);
              setValue("");
            }}
          >
            <option value="">Bitte wählen</option>
            {fields.map((item) => (
              <option key={item.name} value={item.name}>
                {item.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {field && record && (
        <p>
          Bisheriger Wert: <strong>{formatFieldValue(field, record[field.name]) ?? "Leer"}</strong>
        </p>
      )}
      <Field
        label="Neuer Wert"
        error={checked && !clear && !value.trim() ? "Bitte geben Sie den neuen Wert ein." : null}
        hint={field?.reference ? "Der Verweis muss auf einen vorhandenen Datensatz zeigen." : undefined}
      >
        {(control) => (
          <ValueInput control={control} field={field} value={value} disabled={clear} onChange={setValue} />
        )}
      </Field>
      <Choice label="Feld leeren" checked={clear} onChange={(event) => setClear(event.target.checked)} />
      <Field
        label="Begründung"
        hint="Bitte keine personenbezogenen Daten eintragen."
        error={checked && !reason.trim() ? "Bitte begründen Sie den Vorschlag." : null}
      >
        {(control) => (
          <Textarea {...control} value={reason} maxLength={2000} onChange={(event) => setReason(event.target.value)} />
        )}
      </Field>
      {failure && <ErrorNotice error={failure} />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={pending}>
          Vorschlag speichern
        </Button>
      </DialogActions>
    </form>
  );
}

interface ValueInputProps {
  control: { id: string };
  field: CatalogField | undefined;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}

function ValueInput({ control, field, value, disabled, onChange }: ValueInputProps) {
  if (field?.type === "enum") {
    return (
      <Select {...control} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
        <option value="">Bitte wählen</option>
        {field.enum_values.map((item) => (
          <option key={item} value={item}>
            {formatFieldValue(field, item)}
          </option>
        ))}
      </Select>
    );
  }
  return (
    <Input
      {...control}
      type={field?.type === "date" ? "date" : "text"}
      inputMode={field?.type === "integer" ? "numeric" : undefined}
      maxLength={field?.max_length}
      autoComplete="off"
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}
