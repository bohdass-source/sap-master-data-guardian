"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, Minus } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, DuplicateStatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { DecisionHistory } from "@/components/ui/history";
import { Meter } from "@/components/ui/meter";
import { DetailList, Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { Notice, Skeleton } from "@/components/ui/states";
import { DataTable, Td, Th } from "@/components/ui/table";
import { rememberDataset } from "@/features/datasets/dataset-context";
import { useCatalog } from "@/features/datasets/queries";
import { FieldValue } from "@/features/records/record-fields";
import { useCan } from "@/features/session/session";
import { api } from "@/lib/api-client";
import { KEYS, RESULT_KEYS, useApiMutation } from "@/lib/api-hooks";
import { formatScore } from "@/lib/format";
import {
  DUPLICATE_STATUS_LABELS,
  DUPLICATE_TRANSITION_LABELS,
  ENTITY_LABELS_SINGULAR,
  MATCH_METHOD_LABELS,
} from "@/lib/labels";
import { useUrlState } from "@/lib/url-state";
import type { DuplicateDetail, DuplicateStatus } from "@/types/api";

/** Decisions that settle a pair have to be justified. */
const REASON_REQUIRED: readonly DuplicateStatus[] = ["confirmed_duplicate", "not_duplicate"];

interface DuplicateDetailPanelProps {
  id: string;
  /** The selected data set. */
  datasetId: string;
  onBack: () => void;
}

export function DuplicateDetailPanel({ id, datasetId, onBack }: DuplicateDetailPanelProps) {
  const { update } = useUrlState();
  const detail = useQuery({
    queryKey: [KEYS.duplicates, "detail", id],
    queryFn: ({ signal }) => api.get<DuplicateDetail>(`/duplicates/${id}`, undefined, signal),
  });
  const owner = detail.data?.dataset_id;
  const foreign = owner !== undefined && owner !== datasetId;
  useEffect(() => {
    if (!foreign) return;
    // A link or the browser history can lead to a pair of another data set than the selected one.
    rememberDataset(owner);
    update({ datenbestand: null });
  }, [foreign, owner, update]);

  if (foreign) return <Skeleton rows={10} />;
  return (
    <div className="min-w-0 space-y-6">
      <Button icon={ArrowLeft} onClick={onBack} className="xl:hidden">
        Zur Kandidatenliste
      </Button>
      <QueryView query={detail} rows={10}>
        {(data) => <DetailContent pair={data} />}
      </QueryView>
    </div>
  );
}

function DetailContent({ pair }: { pair: DuplicateDetail }) {
  const catalog = useCatalog();
  const fields = catalog.data?.find((entity) => entity.type === pair.entity_type)?.fields ?? [];
  const compared = new Set(pair.components.map((component) => component.field));
  const remaining = fields.filter((field) => !field.is_key && !compared.has(field.name));

  return (
    <div className="space-y-6">
      <Panel
        title={`Vergleich ${pair.key_a} und ${pair.key_b}`}
        actions={<DuplicateStatusBadge value={pair.status} />}
      >
        <DetailList
          columns={3}
          items={[
            { label: "Ähnlichkeit", value: <strong>{formatScore(pair.score)} von 100</strong> },
            { label: "Verfahren", value: MATCH_METHOD_LABELS[pair.method] },
            { label: "Objekttyp", value: ENTITY_LABELS_SINGULAR[pair.entity_type] },
          ]}
        />
        {pair.blocking_keys.length > 0 && (
          <div className="mt-4">
            <h3 className="text-xs text-ink-faint">Merkmale, über die das Paar gefunden wurde</h3>
            <ul className="mt-1 list-disc pl-4">
              {pair.blocking_keys.map((key) => (
                <li key={key}>{key}</li>
              ))}
            </ul>
          </div>
        )}
        <Notice className="mt-4">{pair.notice_de}</Notice>
      </Panel>
      <Panel title="Felder im Vergleich" flush>
        <DataTable
          label="Felder im Vergleich"
          head={
            <>
              <Th>Feld</Th>
              <Th>
                <span className="font-mono">{pair.key_a}</span>
              </Th>
              <Th>
                <span className="font-mono">{pair.key_b}</span>
              </Th>
              <Th>Ähnlichkeit</Th>
              <Th>Ergebnis</Th>
            </>
          }
        >
          {pair.components.map((component) => (
            <tr key={component.field}>
              <Td className="font-medium">{component.label_de}</Td>
              <Td>{component.value_a ?? <Empty />}</Td>
              <Td>{component.value_b ?? <Empty />}</Td>
              <Td className="w-40 min-w-32">
                {component.similarity === null ? (
                  <span className="text-ink-soft">Nicht vergleichbar</span>
                ) : (
                  <>
                    {formatScore(component.similarity)}
                    <Meter value={component.similarity} className="mt-1" />
                  </>
                )}
              </Td>
              <Td>
                {component.matched ? (
                  <Badge tone="accent" icon={Check}>
                    Stimmt überein
                  </Badge>
                ) : (
                  component.similarity !== null && <Badge icon={Minus}>Weicht ab</Badge>
                )}
              </Td>
            </tr>
          ))}
          {remaining.map((field) => (
            <tr key={field.name}>
              <Td className="font-medium">{field.label}</Td>
              <Td>
                <FieldValue field={field} value={pair.record_a[field.name]} />
              </Td>
              <Td>
                <FieldValue field={field} value={pair.record_b[field.name]} />
              </Td>
              <Td colSpan={2} className="text-ink-soft">
                Nicht bewertet
              </Td>
            </tr>
          ))}
        </DataTable>
      </Panel>
      <div className="grid gap-6 lg:grid-cols-2">
        <DecisionPanel pair={pair} />
        <Panel title="Bisherige Entscheidungen">
          <DecisionHistory decisions={pair.decisions} labels={DUPLICATE_STATUS_LABELS} />
        </Panel>
      </div>
    </div>
  );
}

function Empty() {
  return <span className="text-ink-faint">Leer</span>;
}

function DecisionPanel({ pair }: { pair: DuplicateDetail }) {
  const can = useCan();
  const client = useQueryClient();
  const [target, setTarget] = useState<DuplicateStatus | null>(null);
  const review = useApiMutation({
    mutationFn: (payload: { status: DuplicateStatus; comment: string }) =>
      api.post<DuplicateDetail>(`/duplicates/${pair.id}/review`, payload),
    invalidates: RESULT_KEYS,
    success: "Die Entscheidung wurde gespeichert.",
    onSuccess: (updated) => {
      client.setQueryData([KEYS.duplicates, "detail", pair.id], updated);
      setTarget(null);
    },
  });
  const targets = can("duplicate:review") ? pair.allowed_transitions : [];

  function open(status: DuplicateStatus) {
    review.reset();
    setTarget(status);
  }

  return (
    <Panel title="Entscheidung">
      {targets.length === 0 ? (
        <p className="text-ink-soft">
          {can("duplicate:review")
            ? "Dieser Fall ist abgeschlossen."
            : "Ihre Rolle kann Dubletten ansehen, aber nicht entscheiden."}
        </p>
      ) : (
        <div className="flex flex-col items-stretch gap-2">
          {targets.map((status) => (
            <Button key={status} onClick={() => open(status)}>
              {DUPLICATE_TRANSITION_LABELS[status]}
            </Button>
          ))}
        </div>
      )}
      {target && (
        <ConfirmDialog
          open
          onClose={() => setTarget(null)}
          title={DUPLICATE_TRANSITION_LABELS[target]}
          confirmLabel="Entscheidung speichern"
          comment={REASON_REQUIRED.includes(target) ? "required" : "optional"}
          pending={review.isPending}
          error={review.error}
          onConfirm={(comment) => review.mutate({ status: target, comment })}
        >
          <p>
            Status des Paares: „{DUPLICATE_STATUS_LABELS[pair.status]}“ wird zu „{DUPLICATE_STATUS_LABELS[target]}“. Beide
            Datensätze bleiben unverändert.
          </p>
        </ConfirmDialog>
      )}
    </Panel>
  );
}
