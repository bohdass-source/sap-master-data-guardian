"use client";

import { type SubmitEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { DialogActions } from "@/components/ui/dialog";
import { Choice, Field, Input, Select, Textarea } from "@/components/ui/field";
import { ErrorNotice, Skeleton } from "@/components/ui/states";
import { DataTable, Td, Th } from "@/components/ui/table";
import { useCatalog } from "@/features/datasets/queries";
import { useRules } from "@/features/issues/queries";
import { api } from "@/lib/api-client";
import { KEYS, useApiMutation } from "@/lib/api-hooks";
import { countLabel } from "@/lib/format";
import { SEVERITY_LABELS, WEIGHT_LABELS } from "@/lib/labels";
import {
  type CatalogEntity,
  type ProfileConfig,
  type ProfileCreate,
  type ProfileOut,
  type ProfileUpdate,
  type RuleOut,
  type ScoreWeights,
  SEVERITIES,
} from "@/types/api";

interface ProfileFormProps {
  profile: ProfileOut;
  /** Creates a new profile from this one instead of changing it. */
  copy: boolean;
  onClose: () => void;
  onSaved: (profile: ProfileOut) => void;
}

const WEIGHT_KEYS = Object.keys(WEIGHT_LABELS) as (keyof ScoreWeights)[];
const CODE_PATTERN = /^[a-z][a-z0-9_]{2,59}$/;

const toggle = <T,>(list: readonly T[], item: T, on: boolean): T[] =>
  on ? [...list, item] : list.filter((other) => other !== item);

/** An empty number field means "no limit". */
const numberOrNull = (text: string): number | null => (text === "" ? null : Number(text));

export function ProfileForm({ profile, copy, onClose, onSaved }: ProfileFormProps) {
  const catalog = useCatalog();
  const rules = useRules();
  const [code, setCode] = useState("");
  const [name, setName] = useState(copy ? `${profile.name_de} (Kopie)` : profile.name_de);
  const [description, setDescription] = useState(profile.description_de);
  const [config, setConfig] = useState(profile.configuration);
  const [checked, setChecked] = useState(false);
  const change = (part: Partial<ProfileConfig>) => setConfig({ ...config, ...part });

  const save = useApiMutation({
    mutationFn: () => {
      const body = {
        name_de: name.trim(),
        description_de: description.trim(),
        configuration: config,
      } satisfies ProfileUpdate;
      return copy
        ? api.post<ProfileOut>("/profiles", { code, ...body } satisfies ProfileCreate)
        : api.patch<ProfileOut>(`/profiles/${profile.id}`, body);
    },
    invalidates: [KEYS.profiles],
    success: (saved) => `Das Profil „${saved.name_de}“ wurde gespeichert.`,
    onSuccess: onSaved,
  });

  const weightSum = WEIGHT_KEYS.reduce((sum, key) => sum + config.weights[key], 0);
  const codeError = copy && !CODE_PATTERN.test(code);
  const error = save.error ?? catalog.error ?? rules.error;

  function submit(event: SubmitEvent) {
    event.preventDefault();
    setChecked(true);
    if (!codeError && name.trim() && weightSum > 0) save.mutate();
  }

  if (!catalog.data || !rules.data) return error ? <ErrorNotice error={error} /> : <Skeleton />;
  return (
    <form onSubmit={submit} className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name" error={checked && !name.trim() ? "Bitte geben Sie einen Namen ein." : null}>
          {(control) => (
            <Input {...control} value={name} maxLength={160} onChange={(event) => setName(event.target.value)} />
          )}
        </Field>
        {copy && (
          <Field
            label="Technischer Code"
            hint="Kleinbuchstaben, Ziffern und Unterstriche, mindestens 3 Zeichen"
            error={checked && codeError ? "Bitte geben Sie einen gültigen Code ein." : null}
          >
            {(control) => (
              <Input {...control} value={code} maxLength={60} onChange={(event) => setCode(event.target.value)} />
            )}
          </Field>
        )}
      </div>
      <Field label="Beschreibung">
        {(control) => (
          <Textarea
            {...control}
            value={description}
            maxLength={4000}
            onChange={(event) => setDescription(event.target.value)}
          />
        )}
      </Field>

      <fieldset>
        <legend className="mb-2 text-base font-semibold">Grenzwerte</legend>
        <div className="grid gap-4 sm:grid-cols-3">
          <NumberField
            label="Mindestscore"
            max={100}
            step="any"
            value={config.minimum_score}
            onChange={(value) => change({ minimum_score: value ?? 0 })}
          />
          <NumberField
            label="Referenzverletzungen in %"
            hint="Leer: keine Grenze"
            max={100}
            step="any"
            value={config.max_reference_violation_percent}
            onChange={(value) => change({ max_reference_violation_percent: value })}
          />
          <NumberField
            label="Höchstalter in Tagen"
            hint="Leer: keine Grenze"
            min={1}
            value={config.max_record_age_days}
            onChange={(value) => change({ max_record_age_days: value })}
          />
        </div>
      </fieldset>

      <fieldset>
        <legend className="mb-2 text-base font-semibold">Gewichte des Scores</legend>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-5 sm:items-end">
          {WEIGHT_KEYS.map((key) => (
            <NumberField
              key={key}
              label={WEIGHT_LABELS[key]}
              max={100}
              step="any"
              value={config.weights[key]}
              onChange={(value) => change({ weights: { ...config.weights, [key]: value ?? 0 } })}
            />
          ))}
        </div>
        <p role="status" className={`mt-2 text-xs ${weightSum > 0 ? "text-ink-soft" : "font-medium text-critical"}`}>
          {weightSum > 0
            ? "Nur das Verhältnis zählt. Die Summe muss nicht 100 ergeben."
            : "Mindestens ein Gewicht muss größer als null sein."}
        </p>
      </fieldset>

      <fieldset>
        <legend className="mb-2 text-base font-semibold">Blockierende Schweregrade</legend>
        <div className="flex flex-wrap gap-4">
          {SEVERITIES.map((severity) => (
            <Choice
              key={severity}
              label={SEVERITY_LABELS[severity]}
              checked={config.blocking_severities.includes(severity)}
              onChange={(event) =>
                change({ blocking_severities: toggle(config.blocking_severities, severity, event.target.checked) })
              }
            />
          ))}
        </div>
      </fieldset>

      <RuleEffects rules={rules.data} config={config} onChange={change} />
      <RequiredData entities={catalog.data} config={config} onChange={change} />

      {error && <ErrorNotice error={error} />}
      <DialogActions>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button type="submit" variant="primary" pending={save.isPending}>
          Profil speichern
        </Button>
      </DialogActions>
    </form>
  );
}

interface NumberFieldProps {
  label: string;
  hint?: string;
  min?: number;
  max?: number;
  step?: number | "any";
  value: number | null;
  onChange: (value: number | null) => void;
}

function NumberField({ label, hint, min = 0, max, step = 1, value, onChange }: NumberFieldProps) {
  return (
    <Field label={label} hint={hint}>
      {(control) => (
        <Input
          {...control}
          type="number"
          min={min}
          max={max}
          step={step}
          value={value ?? ""}
          onChange={(event) => onChange(numberOrNull(event.target.value))}
        />
      )}
    </Field>
  );
}

interface ConfigSectionProps {
  config: ProfileConfig;
  onChange: (part: Partial<ProfileConfig>) => void;
}

function RuleEffects({ rules, config, onChange }: ConfigSectionProps & { rules: RuleOut[] }) {
  function setEffect(code: string, effect: string) {
    onChange({
      blocking_rules: toggle(config.blocking_rules.filter((item) => item !== code), code, effect === "blocking"),
      warning_rules: toggle(config.warning_rules.filter((item) => item !== code), code, effect === "warning"),
    });
  }

  function setLimit(code: string, maxFindings: number | null) {
    const { [code]: current, ...others } = config.rule_thresholds;
    const maxPercent = current?.max_percent ?? null;
    const empty = maxFindings === null && maxPercent === null;
    onChange({
      rule_thresholds: empty
        ? others
        : { ...others, [code]: { max_findings: maxFindings, max_percent: maxPercent } },
    });
  }

  return (
    // The browser cannot show its message for an invalid number in a closed section.
    <details onInvalidCapture={(event) => event.currentTarget.setAttribute("open", "")}>
      <summary className="text-base font-semibold">Wirkung einzelner Regeln</summary>
      <div className="mt-3 rounded-md border border-line">
        <DataTable
          label="Wirkung einzelner Regeln"
          head={
            <>
              <Th>Regel</Th>
              <Th>Wirkung</Th>
              <Th>Höchstzahl Befunde</Th>
            </>
          }
        >
          {rules.map(({ rule_code: code, name_de: name }) => (
            <tr key={code}>
              <Td className="min-w-52">
                {code} {name}
              </Td>
              <Td className="min-w-48">
                <Select
                  aria-label={`Wirkung von ${code}`}
                  value={
                    config.warning_rules.includes(code)
                      ? "warning"
                      : config.blocking_rules.includes(code)
                        ? "blocking"
                        : ""
                  }
                  onChange={(event) => setEffect(code, event.target.value)}
                >
                  <option value="">Nach Schweregrad</option>
                  <option value="blocking">Blockiert immer</option>
                  <option value="warning">Warnt nur</option>
                </Select>
              </Td>
              <Td className="min-w-32">
                <Input
                  type="number"
                  min={0}
                  aria-label={`Höchstzahl Befunde für ${code}`}
                  placeholder="Keine"
                  value={config.rule_thresholds[code]?.max_findings ?? ""}
                  onChange={(event) => setLimit(code, numberOrNull(event.target.value))}
                />
              </Td>
            </tr>
          ))}
        </DataTable>
      </div>
    </details>
  );
}

function RequiredData({ entities, config, onChange }: ConfigSectionProps & { entities: CatalogEntity[] }) {
  return (
    <fieldset>
      <legend className="mb-2 text-base font-semibold">Pflichtdaten</legend>
      <div className="space-y-2">
        {entities.map((entity) => {
          const fields = config.required_fields[entity.type] ?? [];
          return (
            <details key={entity.type} className="rounded-md border border-line p-3">
              <summary>
                <span className="font-medium">{entity.label_plural}</span>{" "}
                <span className="text-ink-soft">
                  ({config.required_entities.includes(entity.type) ? "erforderlich" : "optional"},{" "}
                  {countLabel(fields.length, "Pflichtfeld", "Pflichtfelder")})
                </span>
              </summary>
              <div className="mt-3 space-y-3">
                <Choice
                  label="Objekttyp muss vorhanden sein"
                  checked={config.required_entities.includes(entity.type)}
                  onChange={(event) =>
                    onChange({ required_entities: toggle(config.required_entities, entity.type, event.target.checked) })
                  }
                />
                <div className="grid gap-2 sm:grid-cols-2">
                  {entity.fields
                    .filter((field) => !field.is_key)
                    .map((field) => (
                      <Choice
                        key={field.name}
                        label={field.label}
                        checked={fields.includes(field.name)}
                        onChange={(event) =>
                          onChange({
                            required_fields: {
                              ...config.required_fields,
                              [entity.type]: toggle(fields, field.name, event.target.checked),
                            },
                          })
                        }
                      />
                    ))}
                </div>
              </div>
            </details>
          );
        })}
      </div>
    </fieldset>
  );
}
