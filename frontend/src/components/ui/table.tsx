"use client";

import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown } from "lucide-react";
import { type ReactNode, type TdHTMLAttributes, type ThHTMLAttributes, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";
import { formatCount } from "@/lib/format";
import type { SortOrder } from "@/types/api";

interface DataTableProps {
  /** Accessible name of the table and its scroll area. */
  label: string;
  head: ReactNode;
  children: ReactNode;
  className?: string;
}

export function DataTable({ label, head, children, className }: DataTableProps) {
  return (
    // Focusable, so that keyboard users can scroll wide tables.
    <div role="group" aria-label={label} tabIndex={0} className="overflow-x-auto focus-visible:-outline-offset-2">
      <table aria-label={label} className={cn("w-full border-collapse text-left", className)}>
        <thead className="border-y border-line bg-sunken/60 text-xs text-ink-soft">
          <tr>{head}</tr>
        </thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
    </div>
  );
}

interface CellProps {
  numeric?: boolean;
}

export function Th({ numeric, className, ...props }: ThHTMLAttributes<HTMLTableCellElement> & CellProps) {
  return (
    <th
      scope="col"
      className={cn(
        "px-3 py-2 font-medium whitespace-nowrap first:pl-4 last:pr-4",
        numeric && "text-right",
        className,
      )}
      {...props}
    />
  );
}

export function Td({ numeric, className, ...props }: TdHTMLAttributes<HTMLTableCellElement> & CellProps) {
  return (
    <td
      className={cn(
        "px-3 py-2 align-top first:pl-4 last:pr-4",
        numeric && "text-right whitespace-nowrap",
        className,
      )}
      {...props}
    />
  );
}

interface SortThProps extends CellProps {
  column: string;
  sort: string;
  order: SortOrder;
  onSort: (column: string, order: SortOrder) => void;
  children: ReactNode;
}

export function SortTh({ column, sort, order, onSort, numeric, children }: SortThProps) {
  const active = sort === column;
  const Icon = !active ? ChevronsUpDown : order === "asc" ? ArrowUp : ArrowDown;
  return (
    <Th numeric={numeric} aria-sort={active ? (order === "asc" ? "ascending" : "descending") : undefined}>
      <button
        type="button"
        onClick={() => onSort(column, active && order === "desc" ? "asc" : "desc")}
        className={cn(
          "inline-flex min-h-6 items-center gap-1 rounded font-medium hover:text-ink",
          active && "text-ink",
        )}
      >
        {children}
        <Icon aria-hidden className="size-3" />
      </button>
    </Th>
  );
}

interface PaginationProps {
  /** What is being paged, e.g. "Befunde". */
  label: string;
  page: number;
  pageSize: number;
  total: number;
  onPage: (page: number) => void;
}

export function Pagination({ label, page, pageSize, total, onPage }: PaginationProps) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const beyond = page > pages;
  useEffect(() => {
    // The last entry of the last page was deleted, or it no longer matches the filter.
    if (beyond) onPage(pages);
  }, [beyond, pages, onPage]);
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const last = Math.min(total, page * pageSize);
  return (
    <nav
      aria-label={`Seiten: ${label}`}
      className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2"
    >
      <p role="status" className="text-ink-soft tabular-nums">
        {label}: {formatCount(first)} bis {formatCount(last)} von {formatCount(total)}
      </p>
      {pages > 1 && (
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            icon={ChevronLeft}
            disabled={page <= 1}
            aria-label="Vorherige Seite"
            onClick={() => onPage(page - 1)}
          />
          <span className="text-ink-soft tabular-nums">
            Seite {formatCount(page)} von {formatCount(pages)}
          </span>
          <Button
            size="sm"
            icon={ChevronRight}
            disabled={page >= pages}
            aria-label="Nächste Seite"
            onClick={() => onPage(page + 1)}
          />
        </div>
      )}
    </nav>
  );
}
