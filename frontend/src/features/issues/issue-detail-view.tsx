"use client";

import { ArrowLeft, Bot, OctagonAlert } from "lucide-react";
import Link from "next/link";
import { type SubmitEvent, useEffect, useState } from "react";
import { Badge, IssueStatusBadge, SeverityBadge } from "@/components/ui/badge";
import { Button, LinkButton, TEXT_LINK } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Field, Select, Textarea } from "@/components/ui/field";
import { DecisionHistory, History } from "@/components/ui/history";
import { DetailList, PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { ErrorNotice, Notice } from "@/components/ui/states";
import { rememberDataset } from "@/features/datasets/dataset-context";
import { useFieldLabel } from "@/features/datasets/queries";
import { Evidence } from "@/features/issues/evidence";
import { Proposals } from "@/features/issues/proposals";
import { useIssueDetail, useIssueMutation } from "@/features/issues/queries";
import { RecordFields } from "@/features/records/record-fields";
import { useCan, useSession } from "@/features/session/session";
import { describeEvent } from "@/features/settings/audit-details";
import { api } from "@/lib/api-client";
import { formatDate, formatDateTime } from "@/lib/format";
import {
  CATEGORY_LABELS,
  ENTITY_LABELS_SINGULAR,
  ISSUE_STATUS_LABELS,
  ISSUE_TRANSITION_LABELS,
  PROPOSAL_STATUS_LABELS,
} from "@/lib/labels";
import type { IssueDetail, IssueStatus } from "@/types/api";

/** These decisions change what counts as a defect or skip a proposal, so the API demands a reason. */
const REASON_REQUIRED: readonly IssueStatus[] = ["approved", "rejected", "false_positive", "waived"];

export function IssueDetailView({ id }: { id: string }) {
  const issue = useIssueDetail(id);
  const datasetId = issue.data?.dataset_id;
  useEffect(() => {
    // Links can lead to another data set than the selected one.
    if (datasetId) rememberDataset(datasetId);
  }, [datasetId]);

  return (
    <>
      <Link href="/fehlerbearbeitung" className={`${TEXT_LINK} mb-4 inline-flex items-center gap-1`}>
        <ArrowLeft aria-hidden className="size-4" />
        Zur Arbeitsliste
      </Link>
      <QueryView query={issue} rows={10}>
        {(data) => <IssueContent issue={data} />}
      </QueryView>
    </>
  );
}

function IssueContent({ issue }: { issue: IssueDetail }) {
  const can = useCan();
  const fieldLabel = useFieldLabel();
  const previous = issue.previous_decision;
  return (
    <>
      <PageHeader
        title={`${issue.rule_code} ${issue.rule_name}`}
        description={
          <span className="mt-1 flex flex-wrap items-center gap-2">
            <SeverityBadge value={issue.severity} />
            {issue.blocking && (
              <Badge tone="critical" icon={OctagonAlert}>
                Blockierend
              </Badge>
            )}
            <IssueStatusBadge value={issue.status} />
          </span>
        }
        actions={
          can("ai:use") && (
            <LinkButton href={`/ki-assistent?befund=${issue.id}`} icon={Bot}>
              Erläutern lassen
            </LinkButton>
          )
        }
      />
      {issue.latest_snapshot_version > issue.snapshot_version && (
        <Notice tone="warning" className="mb-6" title="Dieser Befund gehört zu einer älteren Version">
          Er stammt aus Version {issue.snapshot_version}, inzwischen gibt es Version {issue.latest_snapshot_version}.
          Korrekturen sind nur für die neueste Version möglich. Ob der Fehler dort noch besteht, zeigt eine Prüfung dieser
          Version.
        </Notice>
      )}
      {previous && (
        <Notice className="mb-6" title="Zu diesem Befund gibt es eine frühere Entscheidung">
          In Version {previous.snapshot_version} lautete der Status „{ISSUE_STATUS_LABELS[previous.status]}“
          {previous.reviewed_at && `, entschieden am ${formatDate(previous.reviewed_at)}`}. Sie wurde nicht automatisch
          übernommen.{" "}
          <Link href={`/fehlerbearbeitung/${previous.issue_id}`} className={TEXT_LINK}>
            Früheren Befund ansehen
          </Link>
        </Notice>
      )}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(20rem,1fr)]">
        <div className="min-w-0 space-y-6">
          <Panel title="Befund">
            <p className="mb-4 text-base">{issue.description}</p>
            <DetailList
              columns={4}
              items={[
                {
                  label: ENTITY_LABELS_SINGULAR[issue.entity_type],
                  value: <span className="font-mono">{issue.entity_id}</span>,
                },
                {
                  label: "Feld",
                  value: issue.field ? fieldLabel(issue.entity_type, issue.field) : "Gesamter Datensatz",
                },
                { label: "Version", value: issue.snapshot_version },
                { label: "Erkannt am", value: formatDateTime(issue.created_at) },
              ]}
            />
          </Panel>
          <Panel title="Nachweis" description="Fakten, auf denen der Befund beruht">
            <Evidence entityType={issue.entity_type} evidence={issue.evidence} />
          </Panel>
          <Proposals issue={issue} />
          <Panel
            title="Betroffener Datensatz"
            description="Personenbezogene Angaben sind maskiert."
            flush={issue.record !== null}
            actions={
              issue.record && (
                <LinkButton
                  size="sm"
                  href={`/datensaetze/${issue.dataset_id}?version=${issue.snapshot_id}&objekttyp=${issue.entity_type}&suche=${encodeURIComponent(issue.entity_id)}`}
                >
                  Unter „Datensätze“ öffnen
                </LinkButton>
              )
            }
          >
            {issue.record ? (
              <RecordFields entityType={issue.entity_type} record={issue.record} highlight={issue.field} />
            ) : (
              <p className="text-ink-soft">Der Datensatz ist in dieser Version nicht vorhanden.</p>
            )}
          </Panel>
          <Panel title="Hinweise zur Regel">
            <div className="space-y-3">
              {issue.proposed_action && (
                <div>
                  <h3 className="font-semibold">Vorgeschlagene Maßnahme</h3>
                  <p>{issue.proposed_action}</p>
                </div>
              )}
              {issue.remediation_guidance !== issue.proposed_action && (
                <div>
                  <h3 className="font-semibold">Allgemeine Anleitung</h3>
                  <p>{issue.remediation_guidance}</p>
                </div>
              )}
              <p className="text-xs text-ink-soft">
                Kategorie {CATEGORY_LABELS[issue.category]}, Regelversion {issue.rule_version}
              </p>
            </div>
          </Panel>
        </div>
        <div className="min-w-0 space-y-6">
          <StatusPanel issue={issue} />
          <AssignmentPanel key={issue.assigned_to?.id ?? "none"} issue={issue} />
          <CommentPanel issue={issue} />
          <Panel title="Bisherige Entscheidungen">
            <DecisionHistory
              decisions={issue.decisions}
              labels={{ ...PROPOSAL_STATUS_LABELS, ...ISSUE_STATUS_LABELS }}
            />
          </Panel>
          <Panel title="Protokoll">
            <History
              empty="Zu diesem Befund ist noch nichts protokolliert."
              items={issue.timeline.map((entry) => ({
                key: entry.id,
                at: entry.created_at,
                actor: entry.actor_name,
                title: entry.action_label,
                body: describeEvent(entry, fieldLabel).join("\n"),
              }))}
            />
          </Panel>
        </div>
      </div>
    </>
  );
}

function StatusPanel({ issue }: { issue: IssueDetail }) {
  const [target, setTarget] = useState<IssueStatus | null>(null);
  const transition = useIssueMutation(
    issue.id,
    (payload: { status: IssueStatus; comment: string }) =>
      api.post<IssueDetail>(`/quality/issues/${issue.id}/transition`, payload),
    "Der Status wurde geändert.",
    () => setTarget(null),
  );

  function open(status: IssueStatus) {
    transition.reset();
    setTarget(status);
  }

  return (
    <Panel title="Status">
      <IssueStatusBadge value={issue.status} />
      {issue.allowed_transitions.length === 0 ? (
        <p className="mt-3 text-ink-soft">
          {issue.proposals.some((proposal) => proposal.status === "proposed")
            ? "Zuerst muss über den offenen Korrekturvorschlag entschieden werden."
            : "Für Ihre Rolle ist derzeit kein Statuswechsel möglich."}
        </p>
      ) : (
        <div className="mt-3 flex flex-col gap-2">
          {issue.allowed_transitions.map((status) => (
            <Button key={status} onClick={() => open(status)}>
              {ISSUE_TRANSITION_LABELS[status]}
            </Button>
          ))}
        </div>
      )}
      {target && (
        <ConfirmDialog
          open
          onClose={() => setTarget(null)}
          title={ISSUE_TRANSITION_LABELS[target]}
          confirmLabel="Status ändern"
          comment={REASON_REQUIRED.includes(target) ? "required" : "optional"}
          pending={transition.isPending}
          error={transition.error}
          onConfirm={(comment) => transition.mutate({ status: target, comment })}
        >
          <p>
            Der Befund wechselt von „{ISSUE_STATUS_LABELS[issue.status]}“ zu „{ISSUE_STATUS_LABELS[target]}“. Die
            Entscheidung wird mit Ihrem Namen protokolliert.
          </p>
        </ConfirmDialog>
      )}
    </Panel>
  );
}

function AssignmentPanel({ issue }: { issue: IssueDetail }) {
  const can = useCan();
  const me = useSession();
  const mayEdit = can("issue:edit");
  const [userId, setUserId] = useState(issue.assigned_to?.id ?? "");
  const assign = useIssueMutation(
    issue.id,
    (user: string | null) => api.put<IssueDetail>(`/quality/issues/${issue.id}/assignee`, { user_id: user }),
    "Die Zuweisung wurde geändert.",
  );

  if (!mayEdit) {
    return (
      <Panel title="Zuweisung">
        <p>{issue.assigned_to?.display_name ?? "Niemandem zugewiesen"}</p>
      </Panel>
    );
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    assign.mutate(userId || null);
  }
  const assigned = issue.assigned_to;
  const former = assigned && !issue.assignees.some((user) => user.id === assigned.id) ? assigned : null;

  return (
    <Panel title="Zuweisung">
      <form onSubmit={submit} className="space-y-3">
        <Field label="Zugewiesen an" hint="Zur Wahl stehen Personen mit passender Rolle und Zugriff.">
          {(control) => (
            <Select
              {...control}
              value={userId}
              onChange={(event) => setUserId(event.target.value)}
            >
              <option value="">Niemand</option>
              {former && <option value={former.id}>{former.display_name} (kein Zugriff mehr)</option>}
              {issue.assignees.map((user) => (
                <option key={user.id} value={user.id}>
                  {user.display_name}
                  {user.id === me.id ? " (ich)" : ""}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {assign.error && <ErrorNotice error={assign.error} />}
        <Button type="submit" pending={assign.isPending} disabled={userId === (issue.assigned_to?.id ?? "")}>
          Zuweisung speichern
        </Button>
      </form>
    </Panel>
  );
}

function CommentPanel({ issue }: { issue: IssueDetail }) {
  const can = useCan();
  const [text, setText] = useState("");
  const comment = useIssueMutation(
    issue.id,
    (body: string) => api.post<IssueDetail>(`/quality/issues/${issue.id}/comments`, { body }),
    "Der Kommentar wurde gespeichert.",
    () => setText(""),
  );

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (text.trim()) comment.mutate(text.trim());
  }

  return (
    <Panel title="Kommentare">
      <History
        empty="Noch kein Kommentar vorhanden."
        items={issue.comments.map((item) => ({
          key: item.id,
          at: item.created_at,
          actor: item.author.display_name,
          body: item.body,
        }))}
      />
      {can("issue:edit") && (
        <form onSubmit={submit} className="mt-4 space-y-3">
          <Field label="Neuer Kommentar" hint="Bitte keine personenbezogenen Daten eintragen.">
            {(control) => (
              <Textarea
                {...control}
                value={text}
                maxLength={4000}
                onChange={(event) => setText(event.target.value)}
              />
            )}
          </Field>
          {comment.error && <ErrorNotice error={comment.error} />}
          <Button type="submit" pending={comment.isPending} disabled={!text.trim()}>
            Kommentar speichern
          </Button>
        </form>
      )}
    </Panel>
  );
}
