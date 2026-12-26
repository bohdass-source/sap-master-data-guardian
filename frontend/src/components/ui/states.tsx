import {
  CircleCheck,
  Info,
  type LucideIcon,
  OctagonAlert,
  RotateCw,
  TriangleAlert,
} from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import type { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/cn";

type NoticeTone = "info" | "good" | "warning" | "error";

const NOTICE_LOOK: Record<NoticeTone, readonly [LucideIcon, string, string]> = {
  info: [Info, "border-line bg-surface", "text-accent"],
  good: [CircleCheck, "border-good/30 bg-good-soft", "text-good"],
  warning: [TriangleAlert, "border-medium/30 bg-medium-soft", "text-medium"],
  error: [OctagonAlert, "border-critical/30 bg-critical-soft", "text-critical"],
};

interface NoticeProps {
  tone?: NoticeTone;
  title?: string;
  /** Announces the notice when it appears. */
  live?: boolean;
  actions?: ReactNode;
  className?: string;
  children?: ReactNode;
}

export function Notice({ tone = "info", title, live = false, actions, className, children }: NoticeProps) {
  const [Icon, box, iconColor] = NOTICE_LOOK[tone];
  const role = live ? (tone === "error" ? "alert" : "status") : undefined;
  return (
    <div role={role} className={cn("flex gap-3 rounded-lg border p-3", box, className)}>
      <Icon aria-hidden className={cn("mt-0.5 size-4 shrink-0", iconColor)} />
      <div className="min-w-0 flex-1 wrap-anywhere">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={title ? "mt-0.5" : undefined}>{children}</div>}
        {actions && <div className="mt-3 flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  );
}

/** Error types of the API validation that a person can act on. */
const INPUT_ERRORS: Record<string, string> = {
  missing: "Angabe fehlt",
  string_too_long: "Text ist zu lang",
  string_too_short: "Text ist zu kurz",
  string_pattern_mismatch: "Format ist ungültig",
  int_parsing: "Es wird eine ganze Zahl erwartet",
  float_parsing: "Es wird eine Zahl erwartet",
  greater_than: "Wert ist zu klein",
  greater_than_equal: "Wert ist zu klein",
  less_than: "Wert ist zu groß",
  less_than_equal: "Wert ist zu groß",
  extra_forbidden: "Unbekannte Angabe",
  uuid_parsing: "Der Link ist beschädigt",
};

/** Validation details of the API as readable lines; other shapes are not shown. */
function detailLines({ details }: ApiError): string[] {
  if (typeof details !== "object" || details === null) return [];
  if (!Array.isArray(details)) {
    return typeof details.reason === "string" ? [`Technischer Hinweis: ${details.reason}`] : [];
  }
  return details.flatMap((detail) => {
    if (typeof detail === "string") return [detail];
    if (typeof detail !== "object" || detail === null || Array.isArray(detail)) return [];
    const { loc, type, message_de: message } = detail;
    if (typeof message === "string") return [message];
    if (typeof type !== "string") return [];
    const text = INPUT_ERRORS[type] ?? "Ungültiger Wert";
    // Only the names inside a body mean something to a person, for example in the settings of a rule.
    const place = Array.isArray(loc) && loc[0] === "body" ? loc.slice(1).join(" › ") : "";
    return [place ? `${place}: ${text}` : text];
  });
}

/** Conflicts caused by the input itself. All other conflicts mean that the shown state was outdated. */
const INPUT_CONFLICTS: readonly string[] = [
  "username_taken",
  "profile_code_taken",
  "self_demotion",
  "last_admin",
  "nothing_to_apply",
];

interface ErrorNoticeProps {
  error: ApiError;
  onRetry?: () => void;
  className?: string;
}

export function ErrorNotice({ error, onRetry, className }: ErrorNoticeProps) {
  const lines = detailLines(error);
  return (
    <Notice
      tone="error"
      live
      title={error.message}
      className={className}
      actions={
        onRetry && (
          <Button size="sm" icon={RotateCw} onClick={onRetry}>
            Erneut versuchen
          </Button>
        )
      }
    >
      {error.status === 409 && !INPUT_CONFLICTS.includes(error.code) && (
        <p>Der angezeigte Stand war nicht mehr aktuell und wurde neu geladen. Bitte prüfen Sie ihn.</p>
      )}
      {lines.length > 0 && (
        <ul className="list-disc pl-4">
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {error.requestId && (
        <p className="mt-1 text-xs text-ink-soft">
          Anfrage-ID: <span className="font-mono select-all">{error.requestId}</span>
        </p>
      )}
    </Notice>
  );
}

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
  actions?: ReactNode;
}

export function EmptyState({ icon: Icon, title, children, actions }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center px-4 py-12 text-center">
      <span className="flex size-12 items-center justify-center rounded-lg bg-sunken text-ink-soft">
        <Icon aria-hidden className="size-6" />
      </span>
      <p className="mt-4 text-base font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-lg text-pretty text-ink-soft">{children}</div>}
      {actions && <div className="mt-4 flex flex-wrap justify-center gap-2">{actions}</div>}
    </div>
  );
}

/** Placeholder lines shaped like the content that follows. */
export function Skeleton({ rows = 4, className }: { rows?: number; className?: string }) {
  return (
    <div role="status" className={cn("space-y-3 p-4", className)}>
      <span className="sr-only">Daten werden geladen</span>
      {Array.from({ length: rows }, (_, index) => (
        <div
          key={index}
          className="h-6 animate-pulse rounded bg-sunken"
          style={{ width: `${100 - ((index * 13) % 40)}%` }}
        />
      ))}
    </div>
  );
}
