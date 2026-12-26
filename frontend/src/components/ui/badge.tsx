import {
  ArrowDown,
  ArrowRight,
  Ban,
  Check,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  CircleDot,
  Clock,
  type LucideIcon,
  Minus,
  OctagonAlert,
  RefreshCw,
  TriangleAlert,
  X,
} from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import {
  DUPLICATE_STATUS_LABELS,
  IMPORT_STATUS_LABELS,
  ISSUE_STATUS_LABELS,
  MAPPING_STATUS_LABELS,
  PROPOSAL_STATUS_LABELS,
  READINESS_STATUS_LABELS,
  RUN_STATUS_LABELS,
  SEVERITY_LABELS,
} from "@/lib/labels";
import type {
  DuplicateStatus,
  ImportStatus,
  IssueStatus,
  MappingStatus,
  ProposalStatus,
  ReadinessStatus,
  RunStatus,
  Severity,
} from "@/types/api";

type Tone = "neutral" | "accent" | "good" | "critical" | "high" | "medium" | "low";

const TONES: Record<Tone, string> = {
  neutral: "bg-sunken text-ink-soft",
  accent: "bg-accent-soft text-accent-strong",
  good: "bg-good-soft text-good",
  critical: "bg-critical-soft text-critical",
  high: "bg-high-soft text-high",
  medium: "bg-medium-soft text-medium",
  low: "bg-low-soft text-low",
};

interface BadgeProps {
  tone?: Tone;
  icon?: LucideIcon;
  children: ReactNode;
}

export function Badge({ tone = "neutral", icon: Icon, children }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        TONES[tone],
      )}
    >
      {Icon && <Icon aria-hidden className="size-3 shrink-0" strokeWidth={2.5} />}
      {children}
    </span>
  );
}

type Look = readonly [Tone, LucideIcon];

export const SEVERITY_LOOK: Record<Severity, Look> = {
  critical: ["critical", OctagonAlert],
  high: ["high", TriangleAlert],
  medium: ["medium", CircleAlert],
  low: ["low", ArrowDown],
};

const ISSUE_LOOK: Record<IssueStatus, Look> = {
  open: ["neutral", CircleDashed],
  in_review: ["accent", CircleDot],
  approved: ["good", Check],
  resolved: ["good", CircleCheck],
  rejected: ["high", X],
  false_positive: ["low", Ban],
  waived: ["low", Minus],
};

const DUPLICATE_LOOK: Record<DuplicateStatus, Look> = {
  new: ["neutral", CircleDashed],
  in_review: ["accent", CircleDot],
  confirmed_duplicate: ["high", Check],
  not_duplicate: ["low", X],
  resolved: ["good", CircleCheck],
};

const RUN_LOOK: Record<RunStatus, Look> = {
  queued: ["neutral", Clock],
  running: ["accent", RefreshCw],
  completed: ["good", CircleCheck],
  failed: ["critical", OctagonAlert],
};

const READINESS_LOOK: Record<ReadinessStatus, Look> = {
  not_assessed: ["neutral", CircleDashed],
  assessment_in_progress: ["accent", RefreshCw],
  requires_remediation: ["high", TriangleAlert],
  ready_for_technical_review: ["good", CircleCheck],
};

const IMPORT_LOOK: Record<ImportStatus, Look> = {
  staged: ["accent", Clock],
  invalid: ["critical", OctagonAlert],
  committed: ["good", CircleCheck],
  discarded: ["low", X],
};

const PROPOSAL_LOOK: Record<ProposalStatus, Look> = {
  proposed: ["accent", CircleDot],
  approved: ["good", Check],
  rejected: ["high", X],
  applied: ["good", CircleCheck],
};

const MAPPING_LOOK: Record<MappingStatus, Look> = {
  unmapped: ["neutral", CircleDashed],
  mapped: ["accent", ArrowRight],
  validated: ["good", CircleCheck],
  requires_sap_consultant_review: ["medium", CircleAlert],
};

function statusBadge<T extends string>(looks: Record<T, Look>, labels: Record<T, string>) {
  return function StatusBadge({ value }: { value: T }) {
    const [tone, icon] = looks[value];
    return (
      <Badge tone={tone} icon={icon}>
        {labels[value]}
      </Badge>
    );
  };
}

export const SeverityBadge = statusBadge(SEVERITY_LOOK, SEVERITY_LABELS);
export const IssueStatusBadge = statusBadge(ISSUE_LOOK, ISSUE_STATUS_LABELS);
export const DuplicateStatusBadge = statusBadge(DUPLICATE_LOOK, DUPLICATE_STATUS_LABELS);
export const RunStatusBadge = statusBadge(RUN_LOOK, RUN_STATUS_LABELS);
export const ReadinessBadge = statusBadge(READINESS_LOOK, READINESS_STATUS_LABELS);
export const ImportStatusBadge = statusBadge(IMPORT_LOOK, IMPORT_STATUS_LABELS);
export const ProposalStatusBadge = statusBadge(PROPOSAL_LOOK, PROPOSAL_STATUS_LABELS);
export const MappingStatusBadge = statusBadge(MAPPING_LOOK, MAPPING_STATUS_LABELS);
