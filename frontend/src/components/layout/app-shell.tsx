"use client";

import { LogOut, Menu, X } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Brand } from "@/components/layout/brand";
import { Navigation } from "@/components/layout/navigation";
import { Button } from "@/components/ui/button";
import { DatasetSwitcher } from "@/features/datasets/dataset-switcher";
import { useSession } from "@/features/session/session";
import { leaveTo } from "@/features/session/unauthorized";
import { api } from "@/lib/api-client";
import { useApiMutation } from "@/lib/api-hooks";
import { ROLE_LABELS } from "@/lib/labels";

export function AppShell({ children }: { children: ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="lg:grid lg:grid-cols-[16rem_minmax(0,1fr)]">
      <a
        href="#inhalt"
        className="sr-only z-50 rounded-md bg-accent px-4 py-2 font-semibold text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Zum Inhalt springen
      </a>
      <aside className="sticky top-0 hidden h-dvh flex-col gap-6 overflow-y-auto bg-shell p-4 lg:flex">
        <Brand />
        <Navigation />
        <Disclaimer />
      </aside>
      {menuOpen && <NavigationDrawer onClose={() => setMenuOpen(false)} />}
      <div className="flex min-h-dvh min-w-0 flex-col">
        <header className="sticky top-0 z-20 flex min-h-16 items-center gap-3 border-b border-line bg-surface px-4 lg:px-6">
          <button
            type="button"
            aria-label="Navigation öffnen"
            onClick={() => setMenuOpen(true)}
            className="flex size-10 shrink-0 items-center justify-center rounded-md border border-line-strong lg:hidden"
          >
            <Menu aria-hidden className="size-5" />
          </button>
          <DatasetSwitcher />
          <UserMenu />
        </header>
        <main id="inhalt" tabIndex={-1} className="w-full max-w-[100rem] flex-1 p-4 outline-none lg:p-6">
          {children}
        </main>
      </div>
    </div>
  );
}

function NavigationDrawer({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => ref.current?.showModal(), []);
  return (
    <dialog
      ref={ref}
      aria-label="Navigation"
      onClose={onClose}
      className="animate-drawer on-shell m-0 h-dvh max-h-none w-72 max-w-[85vw] overflow-y-auto bg-shell p-4 lg:hidden"
    >
      <div className="flex h-full flex-col gap-6">
        <div className="flex items-center justify-between gap-2">
          <Brand />
          <button
            type="button"
            aria-label="Navigation schließen"
            onClick={() => ref.current?.close()}
            className="flex size-10 shrink-0 items-center justify-center rounded-md text-white hover:bg-shell-raised"
          >
            <X aria-hidden className="size-5" />
          </button>
        </div>
        <Navigation onNavigate={() => ref.current?.close()} />
        <Disclaimer />
      </div>
    </dialog>
  );
}

function Disclaimer() {
  return (
    <p className="mt-auto text-xs text-shell-text">
      Unabhängiges Portfolio-Projekt. Kein Produkt der SAP SE und nicht von SAP zertifiziert.
    </p>
  );
}

function UserMenu() {
  const session = useSession();
  const logout = useApiMutation({
    mutationFn: () => api.post<void>("/auth/logout"),
    onSuccess: () => leaveTo("/login"),
  });
  return (
    <div className="ml-auto flex shrink-0 items-center gap-3">
      <div className="hidden text-right leading-tight md:block">
        <p className="font-medium">{session.display_name}</p>
        <p className="text-xs text-ink-soft">{ROLE_LABELS[session.role]}</p>
      </div>
      <Button
        icon={LogOut}
        pending={logout.isPending}
        onClick={() => logout.mutate()}
        aria-label="Abmelden"
        title={logout.error?.message}
      >
        <span className="hidden sm:inline">Abmelden</span>
      </Button>
    </div>
  );
}
