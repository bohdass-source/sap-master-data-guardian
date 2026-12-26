import type { ReactNode } from "react";
import { formatDateTime } from "@/lib/format";
import { statusText } from "@/lib/labels";
import type { DecisionOut, IsoDateTime } from "@/types/api";

interface HistoryItem {
  key: string | number;
  at: IsoDateTime;
  actor: string;
  title?: ReactNode;
  body?: ReactNode;
}

/** Chronological list of events with time and person. */
export function History({ items, empty }: { items: HistoryItem[]; empty: string }) {
  if (items.length === 0) return <p className="text-ink-soft">{empty}</p>;
  return (
    <ol className="space-y-3">
      {items.map((item) => (
        <li key={item.key} className="grid grid-cols-[0.5rem_minmax(0,1fr)] gap-3">
          <span aria-hidden className="mt-1.5 size-2 rounded-full bg-accent" />
          <div className="min-w-0">
            {item.title && <p className="font-medium">{item.title}</p>}
            <p className="text-xs text-ink-soft">
              {item.actor}, <time dateTime={item.at}>{formatDateTime(item.at)}</time>
            </p>
            {item.body && <div className="mt-1 whitespace-pre-line wrap-anywhere">{item.body}</div>}
          </div>
        </li>
      ))}
    </ol>
  );
}

export function DecisionHistory({ decisions, labels }: { decisions: DecisionOut[]; labels: Record<string, string> }) {
  return (
    <History
      empty="Es gibt noch keine Entscheidung."
      items={decisions.map((decision) => ({
        key: decision.id,
        at: decision.created_at,
        actor: decision.decided_by.display_name,
        title: `${statusText(labels, decision.from_status)} → ${statusText(labels, decision.to_status)}`,
        body: decision.comment,
      }))}
    />
  );
}
