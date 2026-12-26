"use client";

import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef } from "react";
import { cn } from "@/lib/cn";

interface TabItem<T extends string> {
  id: T;
  label: string;
}

interface TabsProps<T extends string> {
  label: string;
  items: readonly TabItem<T>[];
  active: T;
  onChange: (id: T) => void;
  children: ReactNode;
}

/** Tab list with arrow key navigation; children are the panel of the active tab. */
export function Tabs<T extends string>({ label, items, active, onChange, children }: TabsProps<T>) {
  const baseId = useId();
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // On narrow screens the active tab can lie outside of the visible part of the list.
    list.current?.querySelector("[aria-selected=true]")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active]);

  function onKeyDown(event: KeyboardEvent) {
    const index = items.findIndex((item) => item.id === active);
    const targets: Record<string, number> = {
      ArrowRight: (index + 1) % items.length,
      ArrowLeft: (index - 1 + items.length) % items.length,
      Home: 0,
      End: items.length - 1,
    };
    const target = targets[event.key];
    const item = target === undefined ? undefined : items[target];
    if (target === undefined || !item) return;
    event.preventDefault();
    onChange(item.id);
    list.current?.querySelectorAll<HTMLButtonElement>("[role=tab]")[target]?.focus();
  }

  return (
    <>
      <div className="mb-4 overflow-x-auto">
        <div
          ref={list}
          role="tablist"
          aria-label={label}
          onKeyDown={onKeyDown}
          className="flex w-max gap-1 rounded-lg bg-sunken p-1"
        >
          {items.map((item) => {
            const selected = item.id === active;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                id={`${baseId}-${item.id}`}
                aria-selected={selected}
                aria-controls={selected ? `${baseId}-panel` : undefined}
                tabIndex={selected ? 0 : -1}
                onClick={() => onChange(item.id)}
                className={cn(
                  "min-h-8 rounded px-3 font-medium whitespace-nowrap transition-colors duration-300 ease-settle focus-visible:-outline-offset-2",
                  selected ? "bg-surface text-ink shadow-xs" : "text-ink-soft hover:text-ink",
                )}
              >
                {item.label}
              </button>
            );
          })}
        </div>
      </div>
      <div role="tabpanel" id={`${baseId}-panel`} aria-labelledby={`${baseId}-${active}`}>
        {children}
      </div>
    </>
  );
}
