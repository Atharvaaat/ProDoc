"use client";

import { useMemo, useState } from "react";
import { Check, Minus, Plus, Pencil, Trash2, FlaskConical, Loader2, Lock } from "lucide-react";
import {
  api,
  errorMessage,
  type Integration,
  type IntegrationIn,
  type IntegrationTestResult,
  type OcrCategory,
  type OcrProviderType,
} from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { cn, timeAgo } from "@/lib/utils";
import { Chip } from "@/components/ui/chip";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions, DialogContent } from "@/components/ui/dialog";
import { Checkbox, Field, Input, Select, Toggle } from "@/components/ui/form";
import { Panel, PanelHeader } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Page, PageHeader, Table, Td, Th, Tr } from "@/components/ui/misc";
import { SettingsFields, TestResultLine, cleanSecrets, defaultSettings, missingRequired } from "@/components/settings-form";

const CATEGORIES: { id: OcrCategory; title: string; description: string }[] = [
  { id: "builtin", title: "Built in", description: "Always available: automatic routing and native PDF text layers." },
  { id: "local", title: "Local engines", description: "Run on this server. No data leaves your infrastructure." },
  { id: "cloud", title: "Cloud OCR APIs", description: "Managed OCR services. Need credentials." },
  { id: "vlm", title: "Vision-language models", description: "OCR, translation and vision through hosted or self-hosted model endpoints." },
];

function integrationBody(i: Integration, patch: Partial<IntegrationIn> = {}): IntegrationIn {
  return { provider_type: i.provider_type, name: i.name, settings: i.settings, enabled: i.enabled, is_default: i.is_default, ...patch };
}

export default function IntegrationsPage() {
  const providers = useApi(() => api.listOcrProviders(), []);
  const integrations = useApi(() => api.listIntegrations(), []);
  const [editing, setEditing] = useState<{ integration?: Integration; providerType?: string } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [testing, setTesting] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, IntegrationTestResult>>({});

  const byType = useMemo(() => Object.fromEntries((providers.data ?? []).map((p) => [p.type, p])), [providers.data]);

  const update = async (i: Integration, patch: Partial<IntegrationIn>) => {
    setActionError(null);
    try {
      await api.updateIntegration(i.id, integrationBody(i, patch));
      integrations.reload();
    } catch (e) {
      setActionError(errorMessage(e));
    }
  };

  const remove = async (i: Integration) => {
    if (!confirm(`Delete integration “${i.name}”? Workflows that reference it will fail.`)) return;
    setActionError(null);
    try {
      await api.deleteIntegration(i.id);
      integrations.reload();
    } catch (e) {
      setActionError(errorMessage(e));
    }
  };

  const test = async (i: Integration) => {
    setTesting(i.id);
    try {
      const r = await api.testIntegration(i.id);
      setTestResults((prev) => ({ ...prev, [i.id]: r }));
      integrations.reload();
    } catch (e) {
      setTestResults((prev) => ({ ...prev, [i.id]: { ok: false, message: errorMessage(e), sample_text: null, latency_ms: null } }));
    } finally {
      setTesting(null);
    }
  };

  const status = (p: OcrProviderType): { label: string; ready: boolean } => {
    if (!p.installed) return { label: "Not installed", ready: false };
    if (p.requires_integration) {
      const has = integrations.data?.some((i) => i.provider_type === p.type && i.enabled);
      return has ? { label: "Configured", ready: true } : { label: "Needs setup", ready: false };
    }
    return { label: "Ready", ready: true };
  };

  return (
    <Page>
      <PageHeader
        title="Models & providers"
        description="OCR engines, cloud APIs and model endpoints, and the integrations that hold their credentials."
        actions={
          <Button variant="primary" onClick={() => setEditing({})} disabled={!providers.data}>
            <Plus /> Add integration
          </Button>
        }
      />

      <ErrorBanner error={actionError} className="mb-4" />

      <Panel className="mb-8">
        <PanelHeader title="Integrations" description="Secret values are write-only. They are never sent back to the browser." />
        {integrations.loading ? (
          <Loading />
        ) : integrations.error ? (
          <ErrorBanner error={integrations.error} className="m-4" />
        ) : !integrations.data?.length ? (
          <EmptyState
            title="No integrations yet"
            description="Add a cloud OCR API or a model endpoint to use it in OCR, translation, vision and media jobs."
            action={
              <Button onClick={() => setEditing({})} disabled={!providers.data}>
                Add integration
              </Button>
            }
          />
        ) : (
          <ul className="divide-y divide-line">
            {integrations.data.map((i) => {
              const p = byType[i.provider_type];
              const result = testResults[i.id] ?? i.last_test;
              return (
                <li key={i.id} className={cn("px-4 py-3", !i.enabled && "bg-fill")}>
                  <div className="flex flex-wrap items-center gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={cn("text-sm font-medium", i.enabled ? "text-ink" : "text-muted")}>{i.name}</span>
                        <Chip>{p?.name ?? i.provider_type}</Chip>
                        {i.is_default && <span className="text-xs text-signal">Default for OCR</span>}
                        {i.secrets_set.length > 0 && (
                          <span className="inline-flex items-center gap-1 text-xs text-faint">
                            <Lock className="h-3 w-3" /> {i.secrets_set.join(", ")}
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-faint">
                        <Mono className="text-xs">{i.id}</Mono> · updated {timeAgo(i.updated_at)}
                      </div>
                    </div>
                    {!i.is_default && i.enabled && (
                      <Button size="sm" variant="ghost" onClick={() => update(i, { is_default: true })}>
                        Make default
                      </Button>
                    )}
                    <label className="flex items-center gap-2 text-small text-muted">
                      <Toggle checked={i.enabled} onChange={(v) => update(i, { enabled: v })} label={`Enable ${i.name}`} />
                      {i.enabled ? "Enabled" : "Disabled"}
                    </label>
                    <Button size="sm" onClick={() => test(i)} disabled={testing === i.id}>
                      {testing === i.id ? <Loader2 className="animate-spin" /> : <FlaskConical />} Test
                    </Button>
                    <Button size="icon-sm" variant="ghost" title="Edit" aria-label={`Edit ${i.name}`} onClick={() => setEditing({ integration: i })}>
                      <Pencil className="text-muted" />
                    </Button>
                    <Button size="icon-sm" variant="ghost" title="Delete" aria-label={`Delete ${i.name}`} onClick={() => remove(i)}>
                      <Trash2 className="text-faint" />
                    </Button>
                  </div>
                  {result && (
                    <div className="mt-2">
                      <TestResultLine result={result} />
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Panel>

      <ErrorBanner error={providers.error} className="mb-4" />
      {providers.loading && <Loading />}
      <div className="space-y-6">
        {CATEGORIES.map((cat) => {
          const items = providers.data?.filter((p) => p.category === cat.id) ?? [];
          if (!items.length) return null;
          return (
            <Panel key={cat.id} className="overflow-hidden">
              <PanelHeader title={cat.title} description={cat.description} />
              <Table>
                <thead>
                  <tr>
                    <Th>Provider</Th>
                    <Th>Boxes</Th>
                    <Th>Status</Th>
                    <Th className="w-0" />
                  </tr>
                </thead>
                <tbody>
                  {items.map((p) => {
                    const st = status(p);
                    const configurable = Object.keys(p.settings_schema ?? {}).length > 0;
                    return (
                      <Tr key={p.type}>
                        <Td className="max-w-[34rem] py-2">
                          <div className="flex items-baseline gap-2">
                            <span className="font-medium">{p.name}</span>
                            <Mono className="text-faint">{p.type}</Mono>
                          </div>
                          {p.description && <div className="text-small text-muted">{p.description}</div>}
                          {!p.installed && p.install_hint && <Mono className="mt-1 block text-xs text-muted">{p.install_hint}</Mono>}
                        </Td>
                        <Td className="text-small whitespace-nowrap text-muted">{p.granularity} level</Td>
                        <Td className="whitespace-nowrap">
                          <span className={cn("inline-flex items-center gap-1.5 text-small", st.ready ? "text-ink" : "text-muted")}>
                            {st.ready ? <Check className="h-3.5 w-3.5" strokeWidth={2.25} /> : <Minus className="h-3.5 w-3.5 text-faint" />}
                            {st.label}
                          </span>
                        </Td>
                        <Td className="text-right">
                          {(p.requires_integration || configurable) && cat.id !== "builtin" && (
                            <Button size="sm" onClick={() => setEditing({ providerType: p.type })} disabled={!p.installed}>
                              {p.requires_integration ? "Set up" : "Configure"}
                            </Button>
                          )}
                        </Td>
                      </Tr>
                    );
                  })}
                </tbody>
              </Table>
            </Panel>
          );
        })}
      </div>

      <Dialog open={editing !== null} onOpenChange={(o) => !o && setEditing(null)}>
        {editing && providers.data && (
          <DialogContent
            title={editing.integration ? `Edit ${editing.integration.name}` : "Add integration"}
            description="Settings are stored on the server. Secrets are encrypted and write-only."
            className="max-w-xl"
          >
            <IntegrationForm
              key={editing.integration?.id ?? editing.providerType ?? "new"}
              providers={providers.data}
              integration={editing.integration}
              initialType={editing.providerType}
              onSaved={(saved, result) => {
                if (result) setTestResults((prev) => ({ ...prev, [saved.id]: result }));
                integrations.reload();
                setEditing(null);
              }}
            />
          </DialogContent>
        )}
      </Dialog>
    </Page>
  );
}

function IntegrationForm({
  providers,
  integration,
  initialType,
  onSaved,
}: {
  providers: OcrProviderType[];
  integration?: Integration;
  initialType?: string;
  onSaved: (i: Integration, test?: IntegrationTestResult) => void;
}) {
  const configurable = providers.filter((p) => p.category !== "builtin" && (p.requires_integration || Object.keys(p.settings_schema).length));
  const [type, setType] = useState(integration?.provider_type ?? initialType ?? configurable[0]?.type ?? "");
  const provider = providers.find((p) => p.type === type);
  const [name, setName] = useState(integration?.name ?? provider?.name ?? "");
  const [settings, setSettings] = useState<Record<string, unknown>>(integration?.settings ?? defaultSettings(provider?.settings_schema));
  const [secrets, setSecrets] = useState<Record<string, string | null>>({});
  const [enabled, setEnabled] = useState(integration?.enabled ?? true);
  const [isDefault, setIsDefault] = useState(integration?.is_default ?? false);
  const [busy, setBusy] = useState<"save" | "test" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const changeType = (t: string) => {
    const p = providers.find((x) => x.type === t);
    setType(t);
    setSettings(defaultSettings(p?.settings_schema));
    setSecrets({});
    if (!integration) setName(p?.name ?? "");
  };

  const applyPreset = (id: string) => {
    const preset = provider?.presets.find((p) => p.id === id);
    if (!preset) return;
    setSettings((s) => ({ ...s, ...preset.settings }));
    if (!integration) setName(preset.name);
  };

  const submit = async (andTest: boolean) => {
    setError(null);
    const missing = missingRequired(provider?.settings_schema, settings, secrets, integration?.secrets_set);
    if (missing) return setError(missing);
    const cs = cleanSecrets(secrets);
    const body: IntegrationIn = {
      provider_type: type,
      name: name.trim() || provider?.name || type,
      settings,
      enabled,
      is_default: isDefault,
      ...(Object.keys(cs).length ? { secrets: cs } : {}),
    };
    setBusy(andTest ? "test" : "save");
    try {
      const saved = integration ? await api.updateIntegration(integration.id, body) : await api.createIntegration(body);
      let result: IntegrationTestResult | undefined;
      if (andTest) {
        try {
          result = await api.testIntegration(saved.id);
        } catch (e) {
          result = { ok: false, message: errorMessage(e), sample_text: null, latency_ms: null };
        }
      }
      onSaved(saved, result);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3">
        <Field label="Provider">
          <Select value={type} onChange={(e) => changeType(e.target.value)} disabled={!!integration}>
            {CATEGORIES.filter((c) => c.id !== "builtin").map((c) => (
              <optgroup key={c.id} label={c.title}>
                {configurable
                  .filter((p) => p.category === c.id)
                  .map((p) => (
                    <option key={p.type} value={p.type} disabled={!p.installed}>
                      {p.name}
                      {p.installed ? "" : " (not installed)"}
                    </option>
                  ))}
              </optgroup>
            ))}
          </Select>
        </Field>
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Production Textract" />
        </Field>
      </div>

      {provider?.description && <p className="text-small text-muted">{provider.description}</p>}

      {provider && provider.presets.length > 0 && (
        <Field label="Preset">
          <Select value="" onChange={(e) => applyPreset(e.target.value)}>
            <option value="">Fill settings from a preset</option>
            {provider.presets.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
                {p.description ? `: ${p.description}` : ""}
              </option>
            ))}
          </Select>
        </Field>
      )}

      {provider && Object.keys(provider.settings_schema).length > 0 && (
        <div className="border-t border-line pt-4">
          <SettingsFields
            schema={provider.settings_schema}
            settings={settings}
            secrets={secrets}
            secretsSet={integration?.secrets_set}
            onSettings={setSettings}
            onSecrets={setSecrets}
          />
        </div>
      )}

      <div className="flex gap-5 border-t border-line pt-4 text-sm">
        <label className="flex items-center gap-2">
          <Checkbox checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> Enabled
        </label>
        <label className="flex items-center gap-2">
          <Checkbox checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} /> Default for OCR
        </label>
      </div>

      <ErrorBanner error={error} />
      <DialogActions>
        <Button onClick={() => submit(true)} disabled={!!busy || !type}>
          {busy === "test" ? <Loader2 className="animate-spin" /> : <FlaskConical />} Save and test
        </Button>
        <Button variant="primary" onClick={() => submit(false)} disabled={!!busy || !type}>
          {busy === "save" ? "Saving" : integration ? "Save changes" : "Create integration"}
        </Button>
      </DialogActions>
    </div>
  );
}
