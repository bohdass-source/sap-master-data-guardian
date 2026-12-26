"use client";

import { Bot, FileText, Lightbulb, Sparkles, Ticket } from "lucide-react";
import Link from "next/link";
import { useCallback, useState } from "react";
import { Badge, SeverityBadge } from "@/components/ui/badge";
import { Button, TEXT_LINK } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { SearchField } from "@/components/ui/search-field";
import { EmptyState, ErrorNotice, Notice } from "@/components/ui/states";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tabs } from "@/components/ui/tabs";
import { GeneratedResult } from "@/features/assistant/generated-result";
import { useAIStatus, usePriorities } from "@/features/assistant/queries";
import { useRuns } from "@/features/assessments/queries";
import { DatasetGate } from "@/features/datasets/dataset-gate";
import { useIssueDetail, useIssues } from "@/features/issues/queries";
import { useCan } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { useApiMutation } from "@/lib/api-hooks";
import { cn } from "@/lib/cn";
import { formatCount, formatDateTime, formatNumber } from "@/lib/format";
import { ENTITY_LABELS_SINGULAR } from "@/lib/labels";
import { oneOf, useUrlState } from "@/lib/url-state";
import type {
  AIStatus,
  AssessmentOut,
  DatasetOut,
  ExplainIssueResponse,
  SummarizeResponse,
  TicketDraftResponse,
} from "@/types/api";

const VIEWS = [
  { id: "befund", label: "Befund erläutern" },
  { id: "ticket", label: "Ticket entwerfen" },
  { id: "zusammenfassung", label: "Prüfung zusammenfassen" },
  { id: "prioritaeten", label: "Prioritäten" },
] as const;
const VIEW_IDS = VIEWS.map((view) => view.id);

export function AssistantView() {
  const can = useCan();
  if (!can("ai:use")) {
    return (
      <>
        <PageHeader title="KI-Assistent" />
        <Notice title="Ihre Rolle kann den Assistenten nicht verwenden">
          Bei Bedarf kann die Administration Ihre Rolle ändern.
        </Notice>
      </>
    );
  }
  return (
    <>
      <PageHeader
        title="KI-Assistent"
        description="Erläutert Befunde anhand gespeicherter Fakten. Er ändert keine Daten und trifft keine Entscheidungen."
      />
      <StatusPanel />
      <DatasetGate>{(dataset) => <AssistantContent key={dataset.id} dataset={dataset} />}</DatasetGate>
    </>
  );
}

const STATUS_BADGES: Record<AIStatus["status"], { tone: "good" | "high" | "medium"; label: string }> = {
  ready: { tone: "good", label: "Bereit" },
  unavailable: { tone: "high", label: "Nicht erreichbar" },
  blocked_by_configuration: { tone: "medium", label: "Durch Konfiguration gesperrt" },
};

function StatusPanel() {
  const status = useAIStatus();
  return (
    <Panel title="Verwendetes Verfahren" className="mb-6">
      <QueryView query={status} rows={2}>
        {(data) => (
          <div className="space-y-2">
            <p className="flex flex-wrap items-center gap-2 font-medium">
              {data.provider_label}
              <Badge tone={STATUS_BADGES[data.status].tone}>{STATUS_BADGES[data.status].label}</Badge>
              {data.active_provider !== "offline" && (
                <span className="text-ink-soft">Modell {data.model}</span>
              )}
            </p>
            <p className="text-ink-soft">{data.message_de}</p>
            <p className={cn(data.external_data_transfer ? "font-medium text-high" : "text-ink-soft")}>
              {data.external_data_transfer
                ? "Fakten werden zur Verarbeitung an einen externen Dienst übertragen."
                : "Es werden keine Daten an externe Dienste übertragen."}
            </p>
          </div>
        )}
      </QueryView>
    </Panel>
  );
}

function AssistantContent({ dataset }: { dataset: DatasetOut }) {
  const { get, update } = useUrlState();
  const view = oneOf(get("ansicht"), VIEW_IDS) || "befund";
  const runs = useRuns(dataset.id);
  return (
    <QueryView query={runs}>
      {({ items }) => {
        const run = items.find((item) => item.status === "completed");
        if (!run) {
          return (
            <div className="rounded-lg border border-line bg-surface">
              <EmptyState icon={Bot} title="Noch keine Prüfung zum Erläutern">
                Der Assistent braucht eine abgeschlossene Prüfung. Starten Sie zuerst eine Datenqualitätsprüfung.
              </EmptyState>
            </div>
          );
        }
        return (
          <Tabs
            label="Funktion des Assistenten"
            items={VIEWS}
            active={view}
            onChange={(next) => update({ ansicht: next === "befund" ? null : next })}
          >
            {(view === "befund" || view === "ticket") && <IssueAssistant key={view} run={run} mode={view} />}
            {view === "zusammenfassung" && <SummaryAssistant run={run} />}
            {view === "prioritaeten" && <Priorities run={run} />}
          </Tabs>
        );
      }}
    </QueryView>
  );
}

function IssueAssistant({ run, mode }: { run: AssessmentOut; mode: "befund" | "ticket" }) {
  const { get, update } = useUrlState();
  const issueId = get("befund");
  return (
    <div className="space-y-6">
      <IssuePicker run={run} selected={issueId} onSelect={(id) => update({ befund: id })} />
      {issueId &&
        (mode === "befund" ? (
          <Explanation key={issueId} issueId={issueId} />
        ) : (
          <TicketDraft key={issueId} issueId={issueId} />
        ))}
    </div>
  );
}

interface IssuePickerProps {
  run: AssessmentOut;
  selected: string;
  onSelect: (id: string) => void;
}

function IssuePicker({ run, selected, onSelect }: IssuePickerProps) {
  const [search, setSearch] = useState("");
  const onSearch = useCallback((value: string) => setSearch(value), []);
  const issues = useIssues({
    dataset_id: run.dataset_id,
    run_id: run.id,
    search,
    sort: "severity",
    order: "desc",
    page_size: 6,
  });
  return (
    <Panel title="Befund auswählen" description={`Aus der Prüfung von Version ${run.snapshot_version}`}>
      <SearchField
        label="Befund suchen"
        value={search}
        placeholder="Schlüssel, Regel oder Text"
        onSearch={onSearch}
        className="mb-3 max-w-md"
      />
      <QueryView query={issues}>
        {(data) =>
          data.items.length === 0 ? (
            <p className="text-ink-soft">Kein Befund passt zur Suche.</p>
          ) : (
            <>
              <ul aria-label="Befunde zur Auswahl" className="grid gap-2 lg:grid-cols-2">
                {data.items.map((issue) => (
                  <li key={issue.id}>
                    <button
                      type="button"
                      aria-pressed={issue.id === selected}
                      onClick={() => onSelect(issue.id)}
                      className={cn(
                        "flex h-full w-full flex-col items-start gap-1 rounded-md border p-3 text-left transition-colors duration-300 ease-settle",
                        issue.id === selected ? "border-accent bg-accent-soft" : "border-line hover:border-line-strong",
                      )}
                    >
                      <span className="flex flex-wrap items-center gap-2 font-medium">
                        <SeverityBadge value={issue.severity} />
                        {issue.rule_code}, {ENTITY_LABELS_SINGULAR[issue.entity_type]}{" "}
                        <span className="font-mono">{issue.entity_id}</span>
                      </span>
                      <span className="line-clamp-2">{issue.description}</span>
                    </button>
                  </li>
                ))}
              </ul>
              {data.total > data.items.length && (
                <p className="mt-3 text-xs text-ink-soft">
                  {formatCount(data.items.length)} von {formatCount(data.total)} Befunden. Grenzen Sie die Auswahl über
                  die Suche ein.
                </p>
              )}
            </>
          )
        }
      </QueryView>
    </Panel>
  );
}

/** The selected finding may come from a link and is then not part of the short list above. */
function SelectedIssue({ issueId }: { issueId: string }) {
  const issue = useIssueDetail(issueId);
  return (
    <QueryView query={issue} rows={1}>
      {(data) => (
        <p>
          <Link href={`/fehlerbearbeitung/${data.id}`} className={TEXT_LINK}>
            {data.rule_code} zu {data.entity_id}
          </Link>
          : {data.description}
        </p>
      )}
    </QueryView>
  );
}

function Explanation({ issueId }: { issueId: string }) {
  const status = useAIStatus();
  const [question, setQuestion] = useState("");
  const explain = useApiMutation({
    mutationFn: (asked: string | null) =>
      api.post<ExplainIssueResponse>("/ai/explain-issue", { issue_id: issueId, question: asked }),
  });
  const offline = status.data?.active_provider === "offline";
  const result = explain.data?.result;

  return (
    <>
      <Panel title="Gewählter Befund">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            explain.mutate(offline ? null : question.trim() || null);
          }}
          className="space-y-4"
        >
          <SelectedIssue issueId={issueId} />
          {!offline && (
            <Field label="Frage zum Befund (optional)" hint="Bitte keine personenbezogenen Daten eintragen.">
              {(control) => (
                <Textarea
                  {...control}
                  rows={2}
                  maxLength={500}
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                />
              )}
            </Field>
          )}
          {explain.error && <ErrorNotice error={explain.error} />}
          <Button type="submit" variant="primary" icon={Lightbulb} pending={explain.isPending}>
            Erläuterung erstellen
          </Button>
        </form>
      </Panel>
      {explain.data && result && (
        <GeneratedResult
          title="Erläuterung zum Befund"
          cited={result.cited_facts}
          facts={explain.data.facts}
          meta={explain.data.meta}
          asked={explain.variables !== null}
          sections={[
            { title: "Zusammenfassung", content: result.summary },
            { title: "Bedeutung für die Migration", content: result.migration_impact },
            { title: "Abhängigkeiten", content: result.dependencies },
            { title: "Empfohlene Schritte", content: result.recommended_steps },
            { title: "Grenzen dieser Erläuterung", content: result.limitations },
          ]}
        />
      )}
    </>
  );
}

function TicketDraft({ issueId }: { issueId: string }) {
  const draft = useApiMutation({
    mutationFn: () => api.post<TicketDraftResponse>("/ai/ticket-draft", { issue_id: issueId }),
  });
  const result = draft.data?.result;
  return (
    <>
      <Panel title="Gewählter Befund">
        <div className="space-y-4">
          <SelectedIssue issueId={issueId} />
          {draft.error && <ErrorNotice error={draft.error} />}
          <Button variant="primary" icon={Ticket} pending={draft.isPending} onClick={() => draft.mutate()}>
            Ticketentwurf erstellen
          </Button>
        </div>
      </Panel>
      {draft.data && result && (
        <GeneratedResult
          title={result.title}
          cited={result.cited_facts}
          facts={draft.data.facts}
          meta={draft.data.meta}
          sections={[
            { title: "Beschreibung", content: result.description },
            { title: "Abnahmekriterien", content: result.acceptance_criteria },
          ]}
        />
      )}
    </>
  );
}

function SummaryAssistant({ run }: { run: AssessmentOut }) {
  const summarize = useApiMutation({
    mutationFn: () => api.post<SummarizeResponse>("/ai/summarize", { run_id: run.id }),
  });
  const result = summarize.data?.result;
  return (
    <div className="space-y-6">
      <Panel title="Letzte Prüfung">
        <div className="space-y-4">
          <p>
            Version {run.snapshot_version}, Profil „{run.profile_name}“, abgeschlossen am{" "}
            {formatDateTime(run.finished_at)}
          </p>
          {summarize.error && <ErrorNotice error={summarize.error} />}
          <Button variant="primary" icon={FileText} pending={summarize.isPending} onClick={() => summarize.mutate()}>
            Zusammenfassung erstellen
          </Button>
        </div>
      </Panel>
      {summarize.data && result && (
        <GeneratedResult
          title="Zusammenfassung der Prüfung"
          cited={result.cited_facts}
          facts={summarize.data.facts}
          meta={summarize.data.meta}
          sections={[
            { title: "Überblick", content: result.summary },
            { title: "Wichtigste Ergebnisse", content: result.key_findings },
            { title: "Nächste Schritte", content: result.next_steps },
          ]}
        />
      )}
    </div>
  );
}

function Priorities({ run }: { run: AssessmentOut }) {
  const priorities = usePriorities(run.id);
  return (
    <Panel
      title="Empfohlene Reihenfolge der Bearbeitung"
      description="Berechnet nach festen Regeln, ohne Sprachmodell"
      flush
    >
      <QueryView query={priorities}>
        {(data) =>
          data.items.length === 0 ? (
            <EmptyState icon={Sparkles} title="Nichts zu priorisieren">
              Die letzte Prüfung hat keine offenen Befunde.
            </EmptyState>
          ) : (
            <>
              <DataTable
                label="Empfohlene Reihenfolge"
                head={
                  <>
                    <Th numeric>Rang</Th>
                    <Th>Regel</Th>
                    <Th numeric>Befunde</Th>
                    <Th numeric>Blockierend</Th>
                    <Th numeric>Abhängige Datensätze</Th>
                    <Th numeric>Prioritätswert</Th>
                    <Th>Begründung</Th>
                  </>
                }
              >
                {data.items.map((item) => (
                  <tr key={item.rule_code}>
                    <Td numeric>{item.rank}</Td>
                    <Td className="min-w-52">
                      <Link href={`/datenqualitaet?regel=${item.rule_code}`} className={TEXT_LINK}>
                        {item.rule_code} {item.rule_name}
                      </Link>
                    </Td>
                    <Td numeric>{formatCount(item.findings)}</Td>
                    <Td numeric>{formatCount(item.blocking)}</Td>
                    <Td numeric>{formatCount(item.dependent_records)}</Td>
                    <Td numeric>{formatNumber(item.priority_score)}</Td>
                    <Td className="min-w-72">{item.reason_de}</Td>
                  </tr>
                ))}
              </DataTable>
              <p className="border-t border-line p-4 text-xs text-ink-soft">{data.method_de}</p>
            </>
          )
        }
      </QueryView>
    </Panel>
  );
}
