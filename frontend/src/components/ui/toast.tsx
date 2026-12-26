"use client";

import { CircleCheck, X } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useRef, useState } from "react";

const VISIBLE_MS = 7000;

interface ToastItem {
  id: number;
  message: string;
}

const ToastContext = createContext<((message: string) => void) | null>(null);

/** Announces the success of an action. Errors are shown next to the control that caused them. */
export function useToast(): (message: string) => void {
  const notify = useContext(ToastContext);
  if (!notify) throw new Error("useToast needs a ToastProvider");
  return notify;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(0);

  const remove = useCallback((id: number) => setItems((current) => current.filter((item) => item.id !== id)), []);
  const notify = useCallback(
    (message: string) => {
      const id = nextId.current++;
      setItems((current) => [...current.slice(-2), { id, message }]);
      setTimeout(() => remove(id), VISIBLE_MS);
    },
    [remove],
  );

  return (
    <ToastContext value={notify}>
      {children}
      <div
        role="status"
        aria-label="Meldungen"
        className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col items-end gap-2"
      >
        {items.map((item) => (
          <div
            key={item.id}
            className="animate-dialog on-shell pointer-events-auto flex max-w-md items-start gap-3 rounded-lg bg-shell p-3 text-white shadow-lg"
          >
            <CircleCheck aria-hidden className="mt-0.5 size-4 shrink-0 text-aurora" />
            <p>{item.message}</p>
            <button
              type="button"
              aria-label="Meldung schließen"
              onClick={() => remove(item.id)}
              className="-m-1 flex size-6 shrink-0 items-center justify-center rounded hover:bg-shell-raised"
            >
              <X aria-hidden className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext>
  );
}
