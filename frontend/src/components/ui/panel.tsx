import { type ReactNode, useId } from "react";
import { cn } from "@/lib/cn";

interface PanelProps {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  /** Removes the inner padding, for tables that reach the edges. */
  flush?: boolean;
  className?: string;
  children: ReactNode;
}

export function Panel({ title, description, actions, flush = false, className, children }: PanelProps) {
  const headingId = useId();
  return (
    <section
      aria-labelledby={headingId}
      className={cn("min-w-0 overflow-hidden rounded-lg border border-line bg-surface", className)}
    >
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 pt-4 pb-3">
        <div className="min-w-0">
          <h2 id={headingId} className="text-base font-semibold">
            {title}
          </h2>
          {description && <p className="mt-0.5 max-w-3xl text-ink-soft">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      <div className={flush ? undefined : "px-4 pb-4"}>{children}</div>
    </section>
  );
}

interface PageHeaderProps {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}

export function PageHeader({ title, description, actions }: PageHeaderProps) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-ink-soft">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

interface DetailItem {
  /** Needed when labels can be equal, for example while they are loading. */
  id?: string;
  label: string;
  value: ReactNode;
}

export function DetailList({ items, columns = 1 }: { items: DetailItem[]; columns?: 1 | 2 | 3 | 4 }) {
  const grid = {
    1: "",
    2: "sm:grid-cols-2",
    3: "grid-cols-2 sm:grid-cols-3",
    4: "grid-cols-2 xl:grid-cols-4",
  }[columns];
  return (
    <dl className={cn("grid gap-x-6 gap-y-3", grid)}>
      {items.map((item) => (
        <div key={item.id ?? item.label} className="min-w-0">
          <dt className="text-xs text-ink-faint">{item.label}</dt>
          <dd className="mt-0.5 wrap-anywhere">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}
