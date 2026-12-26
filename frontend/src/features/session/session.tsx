"use client";

import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext } from "react";
import { ErrorNotice } from "@/components/ui/states";
import { api, setCsrfToken } from "@/lib/api-client";
import { KEYS } from "@/lib/api-hooks";
import type { Permission, SessionInfo } from "@/types/api";

const SessionContext = createContext<SessionInfo | null>(null);

export function useSession(): SessionInfo {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs a SessionProvider");
  return session;
}

/** The API enforces permissions; the UI only hides what the role cannot do anyway. */
export function useCan(): (permission: Permission) => boolean {
  const { permissions } = useSession();
  return (permission) => permissions.includes(permission);
}

async function loadSession(signal: AbortSignal): Promise<SessionInfo> {
  const session = await api.get<SessionInfo>("/auth/me", undefined, signal);
  setCsrfToken(session.csrf_token);
  return session;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const { data, error, refetch } = useQuery({
    queryKey: [KEYS.session],
    queryFn: ({ signal }) => loadSession(signal),
    staleTime: 5 * 60_000,
  });

  if (data) return <SessionContext value={data}>{children}</SessionContext>;
  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      {error && error.status !== 401 ? (
        <ErrorNotice error={error} onRetry={() => void refetch()} className="max-w-md" />
      ) : (
        <p role="status" className="text-ink-soft">
          Sitzung wird geprüft
        </p>
      )}
    </main>
  );
}
