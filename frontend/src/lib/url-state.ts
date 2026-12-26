"use client";

import { useSearchParams } from "next/navigation";
import { useCallback } from "react";

type Changes = Record<string, string | null | undefined>;

/**
 * Filter, sort and selection state in the URL. history.pushState/replaceState keeps useSearchParams in sync
 * without asking the server for the page again.
 */
export function useUrlState() {
  const params = useSearchParams();

  const update = useCallback((changes: Changes, mode: "replace" | "push" = "replace") => {
    const next = new URLSearchParams(window.location.search);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    const search = next.toString();
    const url = `${window.location.pathname}${search ? `?${search}` : ""}`;
    if (mode === "push") window.history.pushState(null, "", url);
    else window.history.replaceState(null, "", url);
  }, []);

  return { get: (key: string) => params.get(key) ?? "", update };
}

export function pageFrom(value: string): number {
  const page = Number(value);
  return Number.isInteger(page) && page > 0 ? page : 1;
}

/** Narrows a query parameter to a known value; anything else counts as "not set". */
export function oneOf<T extends string>(value: string, allowed: readonly T[]): T | "" {
  return allowed.find((item) => item === value) ?? "";
}
