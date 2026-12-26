"use client";

import { useQuery } from "@tanstack/react-query";
import { Pencil, UserPlus } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions } from "@/components/ui/dialog";
import { Choice, Field, Input, Select } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { QueryView } from "@/components/ui/query-view";
import { ErrorNotice } from "@/components/ui/states";
import { DataTable, Td, Th } from "@/components/ui/table";
import { api } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { formatDate } from "@/lib/format";
import { ROLE_LABELS } from "@/lib/labels";
import { oneOf } from "@/lib/url-state";
import { type Role, ROLES, type UserCreate, type UserOut, type UserUpdate } from "@/types/api";

const MIN_PASSWORD_LENGTH = 12;
const USERNAME_PATTERN = /^[a-z0-9][a-z0-9._-]{2,79}$/;

export function UserManagement() {
  const users = useQuery({
    queryKey: [KEYS.users],
    queryFn: ({ signal }) => api.get<UserOut[]>("/users", undefined, signal),
  });
  const [form, setForm] = useState<{ user: UserOut | null } | null>(null);
  const close = () => setForm(null);
  return (
    <Panel
      title="Benutzer"
      description="Rollen legen fest, was eine Person sehen und tun darf."
      flush
      actions={
        <Button variant="primary" icon={UserPlus} onClick={() => setForm({ user: null })}>
          Benutzer anlegen
        </Button>
      }
    >
      <QueryView query={users} rows={6}>
        {(items) => (
          <DataTable
            label="Benutzer"
            head={
              <>
                <Th>Name</Th>
                <Th>Benutzername</Th>
                <Th>Rolle</Th>
                <Th>Status</Th>
                <Th>Angelegt am</Th>
                <Th>Aktion</Th>
              </>
            }
          >
            {items.map((user) => (
              <tr key={user.id}>
                <Td className="whitespace-nowrap">
                  {user.display_name}
                  {user.is_demo && (
                    <span className="ml-2">
                      <Badge>Demo</Badge>
                    </span>
                  )}
                </Td>
                <Td className="font-mono">{user.username}</Td>
                <Td>{ROLE_LABELS[user.role]}</Td>
                <Td>{user.is_active ? <Badge tone="good">Aktiv</Badge> : <Badge>Gesperrt</Badge>}</Td>
                <Td>{formatDate(user.created_at)}</Td>
                <Td>
                  <Button
                    size="sm"
                    icon={Pencil}
                    aria-label={`Benutzer ${user.username} bearbeiten`}
                    onClick={() => setForm({ user })}
                  >
                    Bearbeiten
                  </Button>
                </Td>
              </tr>
            ))}
          </DataTable>
        )}
      </QueryView>
      <Dialog open={form !== null} onClose={close} title={form?.user ? "Benutzer bearbeiten" : "Benutzer anlegen"}>
        {form && <UserForm user={form.user} onClose={close} />}
      </Dialog>
    </Panel>
  );
}

function UserForm({ user, onClose }: { user: UserOut | null; onClose: () => void }) {
  const [username, setUsername] = useState("");
  const [name, setName] = useState(user?.display_name ?? "");
  const [role, setRole] = useState<Role>(user?.role ?? "data_steward");
  const [active, setActive] = useState(user?.is_active ?? true);
  const [password, setPassword] = useState("");
  const [checked, setChecked] = useState(false);

  const save = useApiMutation({
    mutationFn: () => {
      if (user) {
        const changes: UserUpdate = { display_name: name.trim(), role, is_active: active };
        return api.patch<UserOut>(`/users/${user.id}`, password ? { ...changes, password } : changes);
      }
      const created: UserCreate = { username, display_name: name.trim(), role, password };
      return api.post<UserOut>("/users", created);
    },
    invalidates: [KEYS.users, KEYS.directory],
    success: (saved) => `Das Konto von ${saved.display_name} wurde gespeichert.`,
    onSuccess: onClose,
  });

  const usernameError = !user && !USERNAME_PATTERN.test(username);
  const passwordError = (!user || password !== "") && password.length < MIN_PASSWORD_LENGTH;

  function submit(event: SubmitEvent) {
    event.preventDefault();
    setChecked(true);
    if (!usernameError && !passwordError && name.trim()) save.mutate();
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {!user && (
        <Field
          label="Benutzername"
          hint="Kleinbuchstaben, Ziffern, Punkt, Bindestrich und Unterstrich, mindestens 3 Zeichen"
          error={checked && usernameError ? "Bitte geben Sie einen gültigen Benutzernamen ein." : null}
        >
          {(control) => (
            <Input
              {...control}
              value={username}
              autoComplete="off"
              maxLength={80}
              onChange={(event) => setUsername(event.target.value)}
            />
          )}
        </Field>
      )}
      <Field label="Anzeigename" error={checked && !name.trim() ? "Bitte geben Sie einen Namen ein." : null}>
        {(control) => (
          <Input {...control} value={name} maxLength={120} onChange={(event) => setName(event.target.value)} />
        )}
      </Field>
      <Field label="Rolle">
        {(control) => (
          <Select {...control} value={role} onChange={(event) => setRole(oneOf(event.target.value, ROLES) || role)}>
            {ROLES.map((item) => (
              <option key={item} value={item}>
                {ROLE_LABELS[item]}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field
        label={user ? "Neues Passwort (optional)" : "Passwort"}
        hint={`Mindestens ${MIN_PASSWORD_LENGTH} Zeichen`}
        error={checked && passwordError ? "Das Passwort ist zu kurz." : null}
      >
        {(control) => (
          <Input
            {...control}
            type="password"
            value={password}
            autoComplete="new-password"
            maxLength={200}
            onChange={(event) => setPassword(event.target.value)}
          />
        )}
      </Field>
      {user && (
        <Choice
          label="Konto ist aktiv"
          hint="Änderungen an Rolle, Status oder Passwort beenden laufende Sitzungen dieser Person."
          checked={active}
          onChange={(event) => setActive(event.target.checked)}
        />
      )}
      {save.error && <ErrorNotice error={save.error} />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={save.isPending}>
          Benutzer speichern
        </Button>
      </DialogActions>
    </form>
  );
}
