import type { Metadata } from "next";
import { LinkButton } from "@/components/ui/button";

export const metadata: Metadata = { title: "Seite nicht gefunden" };

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center p-6 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">Diese Seite gibt es nicht</h1>
      <p className="mt-2 mb-6 max-w-md text-ink-soft">
        Der Link ist veraltet oder die Adresse enthält einen Tippfehler. Auf der Übersicht finden Sie alle Bereiche.
      </p>
      <LinkButton href="/" variant="primary">
        Zur Übersicht
      </LinkButton>
    </main>
  );
}
