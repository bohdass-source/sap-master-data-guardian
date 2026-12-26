import Link from "next/link";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { formatCount } from "@/lib/format";

interface BarSegment {
  label: string;
  value: number;
  /** Background class of the segment, used for the legend as well. */
  color: string;
}

interface BarRow {
  key: string;
  label: ReactNode;
  href?: string;
  segments: BarSegment[];
}

/** Horizontal bars with one shared scale. Every total is printed, so the bars are decorative for screen readers. */
export function BarList({ rows }: { rows: BarRow[] }) {
  const totals = rows.map((row) => row.segments.reduce((sum, segment) => sum + segment.value, 0));
  const max = Math.max(...totals, 1);
  const legend = rows[0] && rows[0].segments.length > 1 ? rows[0].segments : [];
  return (
    <div>
      {legend.length > 0 && (
        <ul className="mb-3 flex flex-wrap gap-4 text-xs text-ink-soft">
          {legend.map((segment) => (
            <li key={segment.label} className="flex items-center gap-2">
              <span aria-hidden className={cn("size-3 rounded-sm", segment.color)} />
              {segment.label}
            </li>
          ))}
        </ul>
      )}
      <ul className="space-y-1">
        {rows.map((row, index) => (
          <BarListRow key={row.key} row={row} total={totals[index] ?? 0} max={max} />
        ))}
      </ul>
    </div>
  );
}

function BarListRow({ row, total, max }: { row: BarRow; total: number; max: number }) {
  const parts = row.segments.length > 1 ? row.segments.filter((segment) => segment.value > 0) : [];
  const breakdown = parts.map((segment) => `${segment.label}: ${formatCount(segment.value)}`).join(", ");
  const content = (
    <>
      <span className="min-w-0 truncate">{row.label}</span>
      <span aria-hidden className="flex h-3 gap-0.5">
        {row.segments
          .filter((segment) => segment.value > 0)
          .map((segment) => (
            <span
              key={segment.label}
              className={cn("h-full min-w-0.5 last:rounded-r", segment.color)}
              style={{ width: `${(segment.value / max) * 100}%` }}
            />
          ))}
      </span>
      <span className="text-right font-medium tabular-nums">
        {formatCount(total)}
        {breakdown && <span className="sr-only"> ({breakdown})</span>}
      </span>
    </>
  );
  const layout = "grid min-h-8 grid-cols-[minmax(0,10rem)_minmax(0,1fr)_3rem] items-center gap-3 rounded";
  return (
    <li title={breakdown || undefined}>
      {row.href ? (
        <Link href={row.href} className={cn(layout, "-mx-2 px-2 transition-colors duration-300 hover:bg-sunken")}>
          {content}
        </Link>
      ) : (
        <div className={layout}>{content}</div>
      )}
    </li>
  );
}
