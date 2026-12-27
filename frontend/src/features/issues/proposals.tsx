"use client";

import { Pencil } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ProposalStatusBadge } from "@/components/ui/badge";
import { Button, TEXT_LINK } from "@/components/ui/button";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { DetailList, Panel } from "@/components/ui/panel";
import { useCatalog, useFieldLabel } from "@/features/datasets/queries";
import { ProposalForm } from "@/features/issues/proposal-form";
import { useIssueMutation } from "@/features/issues/queries";
import { formatFieldValue } from "@/features/records/record-fields";
import { useCan, useSession } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { RESULT_KEYS, useApiMutation } from "@/lib/api-hooks";
import { formatDateTime } from "@/lib/format";
import { ENTITY_LABELS_SINGULAR, ISSUE_STATUS_LABELS } from "@/lib/labels";
import type { IssueDetail, ProposalCreate, ProposalDecision, ProposalOut } from "@/types/api";

export function Proposals({ issue }: { issue: IssueDetail }) {
  const can = useCan();
  const [creating, setCreating] = useState(false);
  const editable = issue.status === "open" || issue.status === "in_review";
  const mayPropose =
    can("correction:propose") && issue.record !== null && issue.snapshot_version === issue.latest_snapshot_version;
  const propose = useIssueMutation(
    issue.id,
    (payload: ProposalCreate) => api.post<IssueDetail>(`/quality/issues/${issue.id}/proposals`, payload),
    "Der Korrekturvorschlag wurde gespeichert.",
    () => setCreating(false),
  );

  return (
    <Panel
      title="Korrekturvorschläge"
      description="Ein Vorschlag wird erst wirksam, wenn eine zweite Person ihn freigibt und eine bereinigte Version erstellt wird."
      actions={
        mayPropose &&
        editable && (
          <Button icon={Pencil} onClick={() => {
              propose.reset();
              setCreating(true);
            }}>
            Korrektur vorschlagen
          </Button>
        )
      }
    >
      {mayPropose && !editable && (
        <p className="mb-3 text-ink-soft">
          Neue Vorschläge sind nur im Status „{ISSUE_STATUS_LABELS.open}“ oder „{ISSUE_STATUS_LABELS.in_review}“ möglich.
        </p>
      )}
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
        <ProposalForm
          entityType={issue.entity_type}
          entityId={issue.entity_id}
          version={issue.snapshot_version}
          record={issue.record}
          initialField={issue.field}
          pending={propose.isPending}
          error={propose.error}
          onSubmit={(payload) => propose.mutate(payload)}
          onClose={() => setCreating(false)}
        />
      </Dialog>
    </Panel>
  );
}

/** With `showRecord` the item also names the record and the finding it belongs to. */
export function ProposalItem({ proposal, showRecord }: { proposal: ProposalOut; showRecord?: boolean }) {
  const me = useSession();
  const fieldLabel = useFieldLabel();
  const field = useCatalog()
    .data?.find((entity) => entity.type === proposal.entity_type)
    ?.fields.find((item) => item.name === proposal.field);
  const [decision, setDecision] = useState<ProposalDecision["decision"] | null>(null);
  const decide = useApiMutation({
    mutationFn: (payload: ProposalDecision) => api.post<ProposalOut>(`/quality/proposals/${proposal.id}/decision`, payload),
    invalidates: RESULT_KEYS,
    success: "Die Entscheidung wurde gespeichert.",
    onSuccess: () => setDecision(null),
  });
  const display = (value: string | null) => (field ? formatFieldValue(field, value) : value) ?? "Leer";
  const revoking = proposal.status === "approved";
  const ownPending = proposal.status === "proposed" && proposal.proposed_by.id === me.id;

  function open(next: ProposalDecision["decision"]) {
    decide.reset();
    setDecision(next);
  }

  return (
    <li className="rounded-md border border-line p-3">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">
          {showRecord && (
            <>
              {ENTITY_LABELS_SINGULAR[proposal.entity_type]} <span className="font-mono">{proposal.entity_id}</span>:{" "}
            </>
          )}
          {fieldLabel(proposal.entity_type, proposal.field)}
        </p>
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
          ...(showRecord
            ? [
                { label: "Datenversion", value: `Version ${proposal.snapshot_version}` },
                {
                  label: "Anlass",
                  value: proposal.issue_id ? (
                    <Link href={`/fehlerbearbeitung/${proposal.issue_id}`} className={TEXT_LINK}>
                      Befund ansehen
                    </Link>
                  ) : (
                    "Änderung ohne Befund"
                  ),
                },
              ]
            : []),
        ]}
      />
      {proposal.can_decide && proposal.status === "proposed" && (
        <div className="mt-3 flex flex-wrap gap-2">
          {proposal.can_approve && (
            <Button variant="primary" onClick={() => open("approved")}>
              Vorschlag freigeben
            </Button>
          )}
          <Button onClick={() => open("rejected")}>Vorschlag ablehnen</Button>
        </div>
      )}
      {proposal.can_decide && !proposal.can_approve && (
        <p className="mt-3 text-xs text-ink-soft">
          Der Vorschlag gehört zu einer älteren Version und kann nur noch abgelehnt werden.
        </p>
      )}
      {proposal.can_revoke && (
        <Button className="mt-3" onClick={() => open("rejected")}>
          Freigabe zurücknehmen
        </Button>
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
          title={decision === "approved" ? "Vorschlag freigeben" : revoking ? "Freigabe zurücknehmen" : "Vorschlag ablehnen"}
          confirmLabel={
            decision === "approved" ? "Freigabe bestätigen" : revoking ? "Rücknahme bestätigen" : "Ablehnung bestätigen"
          }
          danger={decision === "rejected"}
          comment={decision === "rejected" ? "required" : "optional"}
          pending={decide.isPending}
          error={decide.error}
          onConfirm={(comment) => decide.mutate({ decision, comment })}
        >
          <p>
            {decision === "approved"
              ? "Der Wert wird beim Erstellen der nächsten bereinigten Version übernommen. Die geprüfte Version und SAP bleiben unverändert."
              : proposal.issue_id
                ? "Der Vorschlag wird nicht übernommen. Der festgestellte Fehler bleibt bestehen."
                : "Der Vorschlag wird nicht übernommen. Der bisherige Wert bleibt bestehen."}
          </p>
        </ConfirmDialog>
      )}
    </li>
  );
}
