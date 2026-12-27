"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { type SubmitEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { Choice, Field, Input } from "@/components/ui/field";
import { ErrorNotice, Notice } from "@/components/ui/states";
import { SESSION_ENDED, safeReturnPath } from "@/features/session/unauthorized";
import { api, setCsrfToken } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import type { LoginRequest, SessionInfo } from "@/types/api";

export function LoginForm() {
  const client = useQueryClient();
  const router = useRouter();
  const params = useSearchParams();
  const returnTo = params.get("weiter");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [checked, setChecked] = useState(false);

  const login = useApiMutation({
    mutationFn: (credentials: LoginRequest) => api.post<SessionInfo>("/auth/login", credentials),
    onSuccess: (session) => {
      setCsrfToken(session.csrf_token);
      client.clear();
      client.setQueryData([KEYS.session], session);
      router.replace(safeReturnPath(returnTo));
    },
  });

  function submit(event: SubmitEvent) {
    event.preventDefault();
    setChecked(true);
    if (username.trim() && password) login.mutate({ username: username.trim(), password });
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {params.has(SESSION_ENDED) && !login.error && (
        <Notice title="Ihre Sitzung wurde beendet">
          Das geschieht nach Ablauf der Anmeldedauer oder wenn Ihr Konto geändert wurde. Bitte melden Sie sich erneut an.
        </Notice>
      )}
      <Field label="Benutzername" error={checked && !username.trim() ? "Bitte geben Sie den Benutzernamen ein." : null}>
        {(control) => (
          <Input
            {...control}
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
            maxLength={80}
            value={username}
            onChange={(event) => setUsername(event.target.value)}
          />
        )}
      </Field>
      <Field label="Passwort" error={checked && !password ? "Bitte geben Sie das Passwort ein." : null}>
        {(control) => (
          <Input
            {...control}
            name="password"
            type={visible ? "text" : "password"}
            autoComplete="current-password"
            maxLength={200}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        )}
      </Field>
      <Choice label="Eingabe anzeigen" checked={visible} onChange={(event) => setVisible(event.target.checked)} />
      {login.error && <ErrorNotice error={login.error} />}
      <Button type="submit" variant="primary" pending={login.isPending || login.isSuccess} className="w-full">
        Anmelden
      </Button>
    </form>
  );
}
