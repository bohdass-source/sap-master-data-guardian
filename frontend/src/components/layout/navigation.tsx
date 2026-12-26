"use client";

import {
  Bot,
  ClipboardList,
  CopyCheck,
  FileText,
  Gauge,
  LayoutDashboard,
  type LucideIcon,
  Settings,
  ShieldCheck,
  Table2,
  Upload,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useDatasetSelection } from "@/features/datasets/dataset-context";
import { useCan } from "@/features/session/session";
import { cn } from "@/lib/cn";
import type { Permission } from "@/types/api";

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  permission?: Permission;
}

const ITEMS: readonly NavItem[] = [
  { href: "/", label: "Übersicht", icon: LayoutDashboard },
  { href: "/datenimport", label: "Datenimport", icon: Upload },
  { href: "/datensaetze", label: "Datensätze", icon: Table2 },
  { href: "/datenqualitaet", label: "Datenqualität", icon: ShieldCheck },
  { href: "/dubletten", label: "Dublettenprüfung", icon: CopyCheck },
  { href: "/migrationsbereitschaft", label: "Migrationsbereitschaft", icon: Gauge },
  { href: "/fehlerbearbeitung", label: "Fehlerbearbeitung", icon: ClipboardList },
  { href: "/ki-assistent", label: "KI-Assistent", icon: Bot, permission: "ai:use" },
  { href: "/berichte", label: "Berichte", icon: FileText, permission: "report:read" },
  { href: "/einstellungen", label: "Einstellungen", icon: Settings },
];

export function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const can = useCan();
  const { current } = useDatasetSelection();

  return (
    <nav aria-label="Hauptnavigation" className="on-shell">
      <ul className="space-y-0.5">
        {ITEMS.filter((item) => !item.permission || can(item.permission)).map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
          const target = href === "/datensaetze" && current ? `/datensaetze/${current.id}` : href;
          return (
            <li key={href}>
              <Link
                href={target}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex min-h-10 items-center gap-3 rounded-md px-3 font-medium transition-colors duration-300 ease-settle",
                  active ? "bg-shell-raised text-white" : "text-shell-text hover:bg-shell-raised hover:text-white",
                )}
              >
                <Icon aria-hidden className={cn("size-4 shrink-0", active && "text-aurora")} />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
