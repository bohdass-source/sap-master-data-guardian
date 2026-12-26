"use client";

import { Pencil } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { ProposalStatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, Dialog, DialogActions } from "@/components/ui/dialog";
import { Choice, Field, Input, Select, Textarea } from "@/components/ui/field";
import { DetailList, Panel } from "@/components/ui/panel";
import { ErrorNotice } from "@/components/ui/states";
import { useCatalog, useFieldLabel } from "@/features/datasets/queries";
import { useIssueMutation } from "@/features/issues/queries";
import { formatFieldValue } from "@/features/records/record-fields";
import { useCan, useSession } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { formatDateTime } from "@/lib/format";
import { ENTITY_LABELS_SINGULAR } from "@/lib/labels";
import type { CatalogField, IssueDetail, ProposalCreate, ProposalDecision, ProposalOut } from "@/types/api";

export function Proposals({ issue }: { issue: IssueDetail }) {
  const can = useCan();
  const [creating, setCreating] = useState(false);
  const editable = issue.status === "open" || issue.status === "in_review";
  const mayPropose = can("correction:propose") && issue.record !== null;

  return (
    <Panel
      title="Korrekturvorschläge"
      description="Ein Vorschlag wird erst wirksam, wenn eine zweite Person ihn freigibt und eine bereinigte Version erstellt wird."
      actions={
        mayPropose && (
          <Button icon={Pencil} disabled={!editable} onClick={() => setCreating(true)}>
            Korrektur vorschlagen
          </Button>
        )
      }
    >
      {issue.proposals.length === 0 ? (
        <p className="text-ink-soft">Bisher gibt es keinen Vorschlag.</p>
      ) : (
        <ul className="space-y-3">
          {issue.proposals.map((proposal) => (
            <ProposalItem key={proposal.id} proposal={proposal} />
          ))}
        </ul>
      )}
      <Dialog open={creating} onClose={() => setCreating(false)} title="Korrektur vorschlagen">
        <ProposalForm issue={issue} onClose={() => setCreating(false)} />
      </Dialog>
    </Panel>
  );
}

function ProposalItem({ proposal }: { proposal: ProposalOut }) {
  const me = useSession();
  const fieldLabel = useFieldLabel();
  const field = useCatalog()
    .data?.find((entity) => entity.type === proposal.entity_type)
    ?.fields.find((item) => item.name === proposal.field);
  const [decision, setDecision] = useState<ProposalDecision["decision"] | null>(null);
  const decide = useIssueMutation(
    proposal.issue_id,
    (payload: ProposalDecision) => api.post<IssueDetail>(`/quality/proposals/${proposal.id}/decision`, payload),
    "Die Entscheidung wurde gespeichert.",
    () => setDecision(null),
  );
  const display = (value: string | null) => (field ? formatFieldValue(field, value) : value) ?? "Leer";
  const ownPending = proposal.status === "proposed" && proposal.proposed_by.id === me.id;

  function open(next: ProposalDecision["decision"]) {
    decide.reset();
    setDecision(next);
  }

  return (
    <li className="rounded-md border border-line p-3">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">{fieldLabel(proposal.entity_type, proposal.field)}</p>
        <ProposalStatusBadge value={proposal.status} />
      </div>
      <DetailList
        columns={2}
        items={[
          { label: "Bisheriger Wert", value: display(proposal.old_value) },
          { label: "Vorgeschlagener Wert", value: <strong>{display(proposal.new_value)}</strong> },
          { label: "Begründung", value: proposal.reason },
          {
            label: "Vorgeschlagen von",
            value: `${proposal.proposed_by.display_name}, ${formatDateTime(proposal.created_at)}`,
          },
        ]}
      />
      {proposal.can_decide && proposal.status === "proposed" && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => open("approved")}>
            Vorschlag freigeben
          </Button>
          <Button onClick={() => open("rejected")}>Vorschlag ablehnen</Button>
        </div>
      )}
      {ownPending && (
        <p className="mt-3 text-xs text-ink-soft">
          Über Ihren eigenen Vorschlag muss eine andere Person entscheiden (Vier-Augen-Prinzip).
        </p>
      )}
      {decision && (
        <ConfirmDialog
          open
          onClose={() => setDecision(null)}
          title={decision === "approved" ? "Vorschlag freigeben" : "Vorschlag ablehnen"}
          confirmLabel={decision === "approved" ? "Freigabe bestätigen" : "Ablehnung bestätigen"}
          danger={decision === "rejected"}
          comment={decision === "rejected" ? "required" : "optional"}
          pending={decide.isPending}
          error={decide.error}
          onConfirm={(comment) => decide.mutate({ decision, comment })}
        >
          <p>
            {decision === "approved"
              ? "Der Wert wird beim Erstellen der nächsten bereinigten Version übernommen. Die geprüfte Version und SAP bleiben unverändert."
              : "Der Vorschlag wird nicht übernommen. Der festgestellte Fehler bleibt bestehen."}
          </p>
        </ConfirmDialog>
      )}
    </li>
  );
}

function ProposalForm({ issue, onClose }: { issue: IssueDetail; onClose: () => void }) {
  const catalog = useCatalog();
  const fields = (catalog.data?.find((entity) => entity.type === issue.entity_type)?.fields ?? []).filter(
    (field) => !field.is_key,
  );
  const [fieldName, setFieldName] = useState(issue.field ?? "");
  const [value, setValue] = useState("");
  const [clear, setClear] = useState(false);
  const [reason, setReason] = useState("");
  const [checked, setChecked] = useState(false);
  const field = fields.find((item) => item.name === fieldName);

  const propose = useIssueMutation(
    issue.id,
    (payload: ProposalCreate) => api.post<IssueDetail>(`/quality/issues/${issue.id}/proposals`, payload),
    "Der Korrekturvorschlag wurde gespeichert.",
    onClose,
  );
  const error = propose.error ?? catalog.error;

  function submit(event: SubmitEvent) {
    event.preventDefault();
    setChecked(true);
    if (!field || (!clear && !value.trim()) || !reason.trim()) return;
    propose.mutate({ field: field.name, new_value: clear ? null : value.trim(), reason: reason.trim() });
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <p className="text-ink-soft">
        {ENTITY_LABELS_SINGULAR[issue.entity_type]} <span className="font-mono">{issue.entity_id}</span>, Version{" "}
        {issue.snapshot_version}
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
      <Field label="Begründung" error={checked && !reason.trim() ? "Bitte begründen Sie den Vorschlag." : null}>
        {(control) => (
          <Textarea {...control} value={reason} maxLength={2000} onChange={(event) => setReason(event.target.value)} />
        )}
      </Field>
      {error && <ErrorNotice error={error} />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={propose.isPending}>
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
