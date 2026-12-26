"use client";

import { Check, ClipboardCopy } from "lucide-react";
import { Fragment, type ReactNode, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { Notice } from "@/components/ui/states";
import { formatDateTime } from "@/lib/format";
import type { Fact, GenerationMeta } from "@/types/api";

interface ResultSection {
  title: string;
  /** A paragraph or a list of points. */
  content: string | string[];
}

interface GeneratedResultProps {
  title: string;
  sections: ResultSection[];
  cited: string[];
  facts: Fact[];
  meta: GenerationMeta;
  /** A free question was sent with the request. */
  asked?: boolean;
}

/** Generated text beside the verified facts it relies on, with its origin and the duty to check it. */
export function GeneratedResult({ title, sections, cited, facts, meta, asked = false }: GeneratedResultProps) {
  const filled = sections.filter((section) => section.content.length > 0);
  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(20rem,2fr)] xl:items-start">
      <Panel title={title} actions={<CopyButton text={plainText(title, filled, meta)} />}>
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <Badge tone={meta.is_language_model ? "accent" : "neutral"}>{meta.provider_label}</Badge>
          <span className="text-xs text-ink-soft">
            {meta.is_language_model && `Modell ${meta.model}, `}
            erstellt am {formatDateTime(meta.created_at)}
          </span>
        </div>
        {meta.fallback_reason && (
          <Notice tone="warning" className="mb-4" title="Es wurde die regelbasierte Vorlage verwendet">
            {meta.fallback_reason}
          </Notice>
        )}
        {asked && !meta.question_answered && (
          <Notice tone="warning" className="mb-4" title="Ihre Frage wurde nicht beantwortet">
            Die regelbasierte Vorlage kann keine freien Fragen beantworten. Sie erläutert nur den Befund selbst.
          </Notice>
        )}
        <div className="space-y-4">
          {filled.map((section) => (
            <section key={section.title}>
              <h3 className="mb-1 font-semibold">{section.title}</h3>
              {typeof section.content === "string" ? (
                <p className="whitespace-pre-line wrap-anywhere">
                  <CitedText text={section.content} facts={facts} />
                </p>
              ) : (
                <ul className="list-disc space-y-1 pl-4">
                  {section.content.map((item) => (
                    <li key={item}>
                      <CitedText text={item} facts={facts} />
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}
          {cited.length > 0 && (
            <p className="flex flex-wrap items-center gap-1 text-ink-soft">
              Gestützt auf{" "}
              {cited.map((id) => (
                <FactLink key={id} id={id} />
              ))}
            </p>
          )}
        </div>
        <Notice tone="warning" className="mt-6">
          Bitte prüfen Sie dieses Ergebnis fachlich, bevor Sie es verwenden. Die Entscheidung trifft immer eine
          verantwortliche Person.
        </Notice>
      </Panel>
      <Panel title="Verwendete Fakten" description="Angaben aus der Datenbank, nicht vom Assistenten erzeugt">
        <ul className="space-y-3">
          {facts.map((fact) => (
            <li
              key={fact.id}
              id={factAnchor(fact.id)}
              className="grid grid-cols-[2.5rem_minmax(0,1fr)] gap-2 rounded target:bg-accent-soft"
            >
              <span className="font-mono text-xs font-semibold text-accent-strong">{fact.id}</span>
              <div className="min-w-0 wrap-anywhere">
                <p>
                  <span className="text-ink-soft">{fact.label}:</span> <strong>{fact.value}</strong>
                </p>
                <p className="text-xs text-ink-soft">Quelle: {fact.source}</p>
              </div>
            </li>
          ))}
        </ul>
        <p className="mt-4 text-ink-soft">
          {meta.masked_fields.length > 0
            ? `Maskierte Felder: ${meta.masked_fields.join(", ")}`
            : "Es waren keine Felder zu maskieren."}
        </p>
      </Panel>
    </div>
  );
}

const factAnchor = (id: string) => `fakt-${id}`;

function FactLink({ id }: { id: string }) {
  return (
    <a
      href={`#${factAnchor(id)}`}
      aria-label={`Fakt ${id} ansehen`}
      className="rounded bg-accent-soft px-1.5 font-mono text-xs font-semibold text-accent-strong hover:underline"
    >
      {id}
    </a>
  );
}

/** Turns references such as [F3] into links to the fact. */
function CitedText({ text, facts }: { text: string; facts: Fact[] }): ReactNode {
  const known = new Set(facts.map((fact) => fact.id));
  return text.split(/(\[F\d+\])/).map((part, index) => {
    const id = part.slice(1, -1);
    // The parts of one text never change their order.
    return <Fragment key={index}>{part.startsWith("[F") && known.has(id) ? <FactLink id={id} /> : part}</Fragment>;
  });
}

function plainText(title: string, sections: ResultSection[], meta: GenerationMeta): string {
  const body = sections.map(({ title: heading, content }) =>
    [heading, ...(typeof content === "string" ? [content] : content.map((item) => `- ${item}`))].join("\n"),
  );
  return [title, ...body, `Quelle: ${meta.provider_label}. Bitte fachlich prüfen.`].join("\n\n");
}

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      // The browser denies access without HTTPS or permission.
      setState("failed");
    }
    setTimeout(() => setState("idle"), 4000);
  }

  return (
    <>
      <Button size="sm" icon={state === "copied" ? Check : ClipboardCopy} onClick={() => void copy()}>
        Text kopieren
      </Button>
      <span role="status" className="text-xs text-ink-soft">
        {state === "copied" && "In die Zwischenablage kopiert"}
        {state === "failed" && "Kopieren nicht möglich. Bitte markieren Sie den Text."}
      </span>
    </>
  );
}
