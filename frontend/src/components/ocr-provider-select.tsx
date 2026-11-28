"use client";

import { api, type EngineInfo, type Integration, type OcrProviderType } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Select } from "@/components/ui/form";

export interface OcrOptions {
  providers: OcrProviderType[] | undefined;
  integrations: Integration[] | undefined;
  error: Error | undefined;
}

export function useOcrOptions(): OcrOptions {
  const providers = useApi(() => api.listOcrProviders(), []);
  const integrations = useApi(() => api.listIntegrations(), []);
  return { providers: providers.data, integrations: integrations.data, error: providers.error ?? integrations.error };
}

/** Human label for an OCR job's `provider` value (type name or integration name). */
export function ocrProviderLabel(value: string | null | undefined, opts: OcrOptions): string {
  if (!value) return "auto";
  const integ = opts.integrations?.find((i) => i.id === value);
  if (integ) return integ.name;
  return opts.providers?.find((p) => p.type === value)?.name ?? value;
}

/**
 * Provider picker for the OCR engine: built-ins (auto, native), installed local engines, and enabled
 * integrations (value = integration id). Falls back to the engine registry's providers if the OCR
 * provider endpoints are unavailable.
 */
export function OcrProviderSelect({
  value,
  onChange,
  opts,
  engine,
  allowDefault = false,
  className,
}: {
  value: string;
  onChange: (v: string) => void;
  opts: OcrOptions;
  engine?: EngineInfo;
  /** Include an empty "Default" option (value ""). */
  allowDefault?: boolean;
  className?: string;
}) {
  const builtin = opts.providers?.filter((p) => p.category === "builtin") ?? [];
  const local = opts.providers?.filter((p) => p.category === "local") ?? [];
  const integs = opts.integrations ?? [];
  const usable = local.filter((p) => p.installed && !p.requires_integration);
  const notInstalled = local.filter((p) => !p.installed);
  const enabled = integs.filter((i) => i.enabled);
  const disabled = integs.filter((i) => !i.enabled);
  const typeName = (t: string) => opts.providers?.find((p) => p.type === t)?.name ?? t;
  const known = new Set([...builtin.map((b) => b.type), ...local.map((l) => l.type), ...integs.map((i) => i.id), ...(engine?.providers.map((p) => p.name) ?? []), "", "auto", "native"]);

  return (
    <Select className={className} value={value} onChange={(e) => onChange(e.target.value)}>
      {allowDefault && <option value="">Default (auto)</option>}
      {!opts.providers && !opts.integrations ? (
        // Endpoint unavailable: use the engine registry's provider list.
        <>
          {!allowDefault && <option value="auto">auto</option>}
          {engine?.providers
            .filter((p) => p.name !== "auto")
            .map((p) => (
              <option key={p.name} value={p.name} disabled={!p.available}>
                {p.name}
                {p.available ? "" : " (unavailable)"}
              </option>
            ))}
        </>
      ) : (
        <>
          <optgroup label="Built-in">
            {builtin.length ? (
              builtin.map((p) => (
                <option key={p.type} value={p.type}>
                  {p.name}
                </option>
              ))
            ) : (
              <>
                <option value="auto">Auto</option>
                <option value="native">Native text layer</option>
              </>
            )}
          </optgroup>
          {(usable.length > 0 || notInstalled.length > 0) && (
            <optgroup label="Local engines">
              {usable.map((p) => (
                <option key={p.type} value={p.type}>
                  {p.name}
                </option>
              ))}
              {notInstalled.map((p) => (
                <option key={p.type} value={p.type} disabled>
                  {p.name} (not installed)
                </option>
              ))}
            </optgroup>
          )}
          {integs.length > 0 && (
            <optgroup label="Integrations">
              {enabled.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name} · {typeName(i.provider_type)}
                  {i.is_default ? " (default)" : ""}
                </option>
              ))}
              {disabled.map((i) => (
                <option key={i.id} value={i.id} disabled>
                  {i.name} (disabled)
                </option>
              ))}
            </optgroup>
          )}
        </>
      )}
      {!known.has(value) && <option value={value}>{value}</option>}
    </Select>
  );
}
