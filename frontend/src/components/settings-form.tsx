"use client";

import type { SettingField } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Checkbox, Hint, Input, Label, Select } from "@/components/ui/form";

export function defaultSettings(schema: Record<string, SettingField> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, f] of Object.entries(schema ?? {})) {
    if (!f.secret && f.default !== undefined && f.default !== null) out[k] = f.default;
  }
  return out;
}

/** Returns an error message for the first missing required field, or null. */
export function missingRequired(
  schema: Record<string, SettingField> | undefined,
  settings: Record<string, unknown>,
  secrets: Record<string, string | null>,
  secretsSet: string[] = [],
): string | null {
  for (const [k, f] of Object.entries(schema ?? {})) {
    if (!f.required) continue;
    const has = f.secret
      ? (secrets[k] != null && secrets[k] !== "") || (secrets[k] === undefined && secretsSet.includes(k))
      : settings[k] !== undefined && settings[k] !== "" && settings[k] !== null;
    if (!has) return `${f.label} is required`;
  }
  return null;
}

/** Drop untouched ("") secret inputs; keep null (= remove). */
export function cleanSecrets(secrets: Record<string, string | null>): Record<string, string | null> {
  return Object.fromEntries(Object.entries(secrets).filter(([, v]) => v === null || v !== ""));
}

/** All fields of a settings schema. Secrets are write-only: shown as "set", never read back. */
export function SettingsFields({
  schema,
  settings,
  secrets,
  secretsSet = [],
  onSettings,
  onSecrets,
  idPrefix = "setting",
}: {
  schema: Record<string, SettingField>;
  settings: Record<string, unknown>;
  secrets: Record<string, string | null>;
  secretsSet?: string[];
  onSettings: (s: Record<string, unknown>) => void;
  onSecrets: (s: Record<string, string | null>) => void;
  idPrefix?: string;
}) {
  const fields = Object.entries(schema);
  if (!fields.length) return null;
  return (
    <div className="space-y-4">
      {fields.map(([key, f]) => (
        <SettingInput
          key={key}
          id={`${idPrefix}-${key}`}
          field={f}
          value={f.secret ? secrets[key] : settings[key]}
          isSet={secretsSet.includes(key)}
          onChange={(v) => {
            if (f.secret) {
              const next = { ...secrets };
              if (v === undefined) delete next[key];
              else next[key] = v as string | null;
              onSecrets(next);
            } else onSettings({ ...settings, [key]: v });
          }}
        />
      ))}
    </div>
  );
}

function SettingInput({
  id,
  field,
  value,
  isSet,
  onChange,
}: {
  id: string;
  field: SettingField;
  value: unknown;
  isSet: boolean;
  onChange: (v: unknown) => void;
}) {
  const label = (
    <Label htmlFor={id}>
      {field.label}
      {field.required && <span className="text-danger"> *</span>}
      {field.secret && <span className="ml-1.5 font-normal text-faint">secret</span>}
    </Label>
  );
  const help = field.description && <Hint>{field.description}</Hint>;

  if (field.type === "boolean") {
    return (
      <div>
        <label className="flex items-center gap-2 text-sm text-ink">
          <Checkbox id={id} checked={value === undefined ? Boolean(field.default) : Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
          {field.label}
        </label>
        {help}
      </div>
    );
  }

  if (field.secret) {
    const cleared = value === null;
    return (
      <div>
        {label}
        <div className="flex gap-2">
          <Input
            id={id}
            type="password"
            autoComplete="new-password"
            value={typeof value === "string" ? value : ""}
            onChange={(e) => onChange(e.target.value)}
            placeholder={cleared ? "Will be removed on save" : isSet ? "Set. Leave blank to keep." : ""}
            disabled={cleared}
          />
          {isSet && (
            <Button variant="ghost" className="h-9" onClick={() => onChange(cleared ? undefined : null)}>
              {cleared ? "Undo" : "Remove"}
            </Button>
          )}
        </div>
        {help}
      </div>
    );
  }

  if (field.enum?.length) {
    return (
      <div>
        {label}
        <Select id={id} value={value == null ? "" : String(value)} onChange={(e) => onChange(e.target.value || undefined)}>
          {!field.required && <option value="">Not set</option>}
          {field.enum.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </Select>
        {help}
      </div>
    );
  }

  const numeric = field.type === "number" || field.type === "integer";
  return (
    <div>
      {label}
      <Input
        id={id}
        type={numeric ? "number" : "text"}
        step={field.type === "integer" ? 1 : "any"}
        value={value == null ? "" : String(value)}
        placeholder={field.default != null ? String(field.default) : undefined}
        className={numeric ? "font-mono text-code" : undefined}
        onChange={(e) => {
          const raw = e.target.value;
          if (!numeric) return onChange(raw);
          if (raw === "") return onChange(undefined);
          const n = field.type === "integer" ? parseInt(raw, 10) : parseFloat(raw);
          onChange(Number.isNaN(n) ? undefined : n);
        }}
      />
      {help}
    </div>
  );
}

/** Result line for a connectivity test: ink check / red alert, message, latency. */
export function TestResultLine({ result }: { result: { ok: boolean; message: string; latency_ms: number | null; at?: string; sample_text?: string | null } }) {
  return (
    <div className="text-small">
      <div className={result.ok ? "text-ink" : "text-danger"}>
        <span className="font-medium">{result.ok ? "Test passed" : "Test failed"}</span>
        <span className={result.ok ? "text-muted" : undefined}> · {result.message}</span>
        {result.latency_ms != null && <span className="font-mono text-code text-faint"> · {Math.round(result.latency_ms)} ms</span>}
      </div>
      {result.sample_text && (
        <pre className="mt-1.5 max-h-28 overflow-auto rounded-md border border-line bg-fill p-2 font-mono text-xs whitespace-pre-wrap text-ink">{result.sample_text}</pre>
      )}
    </div>
  );
}
