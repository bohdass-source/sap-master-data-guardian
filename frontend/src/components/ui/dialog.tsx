"use client";

import { X } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Textarea } from "@/components/ui/field";
import { ErrorNotice } from "@/components/ui/states";
import type { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/cn";

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  wide?: boolean;
  children: ReactNode;
}

/** Native modal dialog: the browser traps the focus, closes on Escape and restores the focus afterwards. */
export function Dialog({ open, onClose, title, wide = false, children }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    if (open) ref.current?.showModal();
  }, [open]);

  if (!open) return null;
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={onClose}
      className={cn(
        "animate-dialog m-auto max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] overflow-y-auto rounded-lg border border-line bg-surface p-6 text-ink shadow-xl",
        wide ? "max-w-3xl" : "max-w-lg",
      )}
    >
      <div className="mb-4 flex items-start justify-between gap-4">
        <h2 id={titleId} className="text-lg font-semibold">
          {title}
        </h2>
        <button
          type="button"
          aria-label="Dialog schließen"
          onClick={() => ref.current?.close()}
          className="-mt-1 -mr-1 flex size-8 shrink-0 items-center justify-center rounded-md text-ink-soft hover:bg-sunken"
        >
          <X aria-hidden className="size-4" />
        </button>
      </div>
      {children}
    </dialog>
  );
}

export function DialogActions({ children }: { children: ReactNode }) {
  return <div className="mt-6 flex flex-wrap justify-end gap-2">{children}</div>;
}

interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  confirmLabel: string;
  danger?: boolean;
  /** Shows a comment field; "required" blocks the confirmation until it is filled. */
  comment?: "optional" | "required";
  pending: boolean;
  error: ApiError | null;
  onConfirm: (comment: string) => void;
  children: ReactNode;
}

export function ConfirmDialog({ open, onClose, title, children, ...form }: ConfirmDialogProps) {
  return (
    <Dialog open={open} onClose={onClose} title={title}>
      <div className="text-ink-soft">{children}</div>
      <ConfirmForm onClose={onClose} {...form} />
    </Dialog>
  );
}

function ConfirmForm({
  onClose,
  confirmLabel,
  danger = false,
  comment,
  pending,
  error,
  onConfirm,
}: Omit<ConfirmDialogProps, "open" | "title" | "children">) {
  const [text, setText] = useState("");
  const [missing, setMissing] = useState(false);

  function submit(event: React.SubmitEvent) {
    event.preventDefault();
    if (comment === "required" && !text.trim()) {
      setMissing(true);
      return;
    }
    onConfirm(text.trim());
  }

  return (
    <form onSubmit={submit} noValidate className="mt-4">
      {comment && (
        <Field
          label={comment === "required" ? "Begründung" : "Kommentar (optional)"}
          hint="Bitte keine personenbezogenen Daten eintragen."
          error={missing ? "Bitte geben Sie eine Begründung an." : null}
        >
          {(control) => (
            <Textarea
              {...control}
              value={text}
              maxLength={4000}
              onChange={(event) => {
                setText(event.target.value);
                setMissing(false);
              }}
            />
          )}
        </Field>
      )}
      {error && <ErrorNotice error={error} className="mt-4" />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant={danger ? "danger" : "primary"} pending={pending}>
          {confirmLabel}
        </Button>
      </DialogActions>
    </form>
  );
}
