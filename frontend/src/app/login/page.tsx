import type { Metadata } from "next";
import { Brand } from "@/components/layout/brand";
import { LoginForm } from "@/features/session/login-form";

export const metadata: Metadata = { title: "Anmeldung" };

export default function LoginPage() {
  return (
    <div className="grid min-h-dvh grid-rows-[auto_1fr] lg:grid-cols-2 lg:grid-rows-1">
      <header className="flex flex-col justify-between gap-12 bg-shell p-6 text-shell-text lg:p-12">
        <Brand />
        <div className="hidden max-w-md lg:block">
          <p className="text-3xl font-semibold tracking-tight text-balance text-white">
            Stammdaten prüfen, bereinigen und für die Migration bewerten
          </p>
          <p className="mt-4 text-base text-pretty">
            Regeln finden fehlende Angaben, gebrochene Verknüpfungen und mögliche Dubletten. Jede Entscheidung bleibt
            nachvollziehbar.
          </p>
        </div>
        <p className="hidden max-w-md text-xs lg:block">
          Unabhängiges Portfolio-Projekt mit synthetischen Daten. Kein Produkt der SAP SE und nicht von SAP zertifiziert.
          Nordlicht Energie Demo GmbH ist ein fiktives Unternehmen.
        </p>
      </header>
      <main className="flex items-start justify-center p-6 lg:items-center lg:p-12">
        <div className="w-full max-w-sm">
          <h1 className="text-2xl font-semibold tracking-tight">Anmelden</h1>
          <p className="mt-1 mb-6 text-ink-soft">Melden Sie sich mit Ihrem Benutzerkonto an.</p>
          <LoginForm />
          <p className="mt-8 text-xs text-ink-soft lg:hidden">
            Unabhängiges Portfolio-Projekt mit synthetischen Daten. Kein Produkt der SAP SE und nicht von SAP
            zertifiziert.
          </p>
        </div>
      </main>
    </div>
  );
}
