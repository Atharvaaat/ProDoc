"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { AlertCircle, Check, ChevronRight, File, FlaskConical, Folder, Link2, Loader2, Lock, Pencil, Plus, Trash2 } from "lucide-react";
import {
  api,
  errorMessage,
  isUnavailable,
  type Connection,
  type ConnectionIn,
  type ConnectionProviderType,
  type ConnectionTestResult,
  type ImportResult,
} from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { cn, formatBytes, formatDate, formatDuration, plural, timeAgo } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Chip, Status } from "@/components/ui/chip";
import { Dialog, DialogActions, DialogContent } from "@/components/ui/dialog";
import { Checkbox, Field, Input, Select } from "@/components/ui/form";
import { Panel, PanelHeader } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Page, PageHeader, Table, Td, Th, Tr, Unavailable } from "@/components/ui/misc";
import { SettingsFields, cleanSecrets, defaultSettings, missingRequired } from "@/components/settings-form";
import { CollectionSelect, TemplateSelect } from "@/components/collection-dialogs";
import { ImportUrlDialog } from "@/components/import-url-dialog";

const TYPE_LABEL: Record<string, string> = { object_storage: "Object storage", filesystem: "File system", http: "HTTP" };

function HealthMark({ c }: { c: Connection }) {
  if (c.status === "healthy")
    return (
      <span className="inline-flex items-center gap-1.5 text-small text-ink">
        <Check className="h-3.5 w-3.5" strokeWidth={2.25} /> Healthy
      </span>
    );
  if (c.status === "error")
    return (
      <span className="inline-flex items-center gap-1.5 text-small font-medium text-danger" title={c.last_health?.message}>
        <AlertCircle className="h-3.5 w-3.5" /> Error
      </span>
    );
  return <span className="text-small text-faint">Not tested</span>;
}

export default function ConnectionsPage() {
  const providers = useApi(() => api.listConnectionProviders(), []);
  const conns = useApi(() => api.listConnections(), []);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ connection?: Connection } | null>(null);
  const [urlOpen, setUrlOpen] = useState(false);
  const [testing, setTesting] = useState<string | null>(null);
  const [tests, setTests] = useState<Record<string, ConnectionTestResult>>({});
  const [actionError, setActionError] = useState<string | null>(null);

  const byType = useMemo(() => Object.fromEntries((providers.data ?? []).map((p) => [p.type, p])), [providers.data]);
  const unavailable = (conns.error && isUnavailable(conns.error)) || (providers.error && isUnavailable(providers.error));
  const selected = conns.data?.find((c) => c.id === selectedId) ?? conns.data?.[0] ?? null;

  const test = async (c: Connection) => {
    setTesting(c.id);
    try {
      const r = await api.testConnection(c.id);
      setTests((p) => ({ ...p, [c.id]: r }));
    } catch (e) {
      setTests((p) => ({ ...p, [c.id]: { ok: false, message: errorMessage(e), latency_ms: null } }));
    } finally {
      setTesting(null);
      conns.reload();
    }
  };

  const remove = async (c: Connection) => {
    if (!confirm(`Delete the connection “${c.name}”? Documents already imported are kept.`)) return;
    setActionError(null);
    try {
      await api.deleteConnection(c.id);
      if (selectedId === c.id) setSelectedId(null);
      conns.reload();
    } catch (e) {
      setActionError(errorMessage(e));
    }
  };

  return (
    <Page>
      <PageHeader
        title="Connections"
        description="Object stores, file systems and URLs that documents can be imported from."
        actions={
          <>
            <Button onClick={() => setUrlOpen(true)}>
              <Link2 /> Import from URL
            </Button>
            {!unavailable && (
              <Button variant="primary" onClick={() => setEditing({})} disabled={!providers.data}>
                <Plus /> Add connection
              </Button>
            )}
          </>
        }
      />

      {unavailable ? (
        <Panel>
          <Unavailable />
        </Panel>
      ) : (
        <>
          <ErrorBanner error={actionError ?? conns.error ?? providers.error} className="mb-4" />
          <Panel className="mb-6 overflow-hidden">
            {conns.loading ? (
              <Loading />
            ) : !conns.data?.length ? (
              <EmptyState
                title="No connections yet"
                description="Add an S3-compatible bucket, a local folder or another source to browse and import files from it."
                action={
                  <Button variant="primary" onClick={() => setEditing({})} disabled={!providers.data}>
                    Add connection
                  </Button>
                }
              />
            ) : (
              <Table>
                <thead>
                  <tr>
                    <Th>Name</Th>
                    <Th>Provider</Th>
                    <Th>Health</Th>
                    <Th>Last check</Th>
                    <Th className="w-0" />
                  </tr>
                </thead>
                <tbody>
                  {conns.data.map((c) => {
                    const p = byType[c.provider];
                    const t = tests[c.id] ?? c.last_health;
                    return (
                      <Tr key={c.id} selected={selected?.id === c.id} className="cursor-pointer" onClick={(e) => !(e.target as HTMLElement).closest("button") && setSelectedId(c.id)}>
                        <Td>
                          <div className="font-medium">{c.name}</div>
                          <Mono className="text-xs text-faint">{c.id}</Mono>
                        </Td>
                        <Td>
                          <div className="flex items-center gap-2">
                            <Chip>{p?.name ?? c.provider}</Chip>
                            <span className="text-small text-muted">{TYPE_LABEL[c.connection_type] ?? c.connection_type}</span>
                            {c.secrets_set.length > 0 && <Lock className="h-3 w-3 text-faint" aria-label="Has secrets" />}
                          </div>
                        </Td>
                        <Td>
                          <HealthMark c={c} />
                        </Td>
                        <Td className="max-w-[18rem] text-small text-muted">
                          {t ? (
                            <span className="block truncate" title={t.message}>
                              {t.at ? timeAgo(t.at) : "Just now"}
                              {t.latency_ms != null && <Mono className="ml-1.5 text-faint">{Math.round(t.latency_ms)} ms</Mono>}
                              {!t.ok && <span className="text-danger"> · {t.message}</span>}
                            </span>
                          ) : (
                            "—"
                          )}
                        </Td>
                        <Td>
                          <div className="flex items-center justify-end gap-1">
                            <Button size="sm" onClick={() => test(c)} disabled={testing === c.id}>
                              {testing === c.id ? <Loader2 className="animate-spin" /> : <FlaskConical />} Test
                            </Button>
                            <Button size="icon-sm" variant="ghost" title="Edit" aria-label={`Edit ${c.name}`} onClick={() => setEditing({ connection: c })}>
                              <Pencil className="text-muted" />
                            </Button>
                            <Button size="icon-sm" variant="ghost" title="Delete" aria-label={`Delete ${c.name}`} onClick={() => remove(c)}>
                              <Trash2 className="text-faint" />
                            </Button>
                          </div>
                        </Td>
                      </Tr>
                    );
                  })}
                </tbody>
              </Table>
            )}
          </Panel>

          {selected && <ConnectionDetail key={selected.id} connection={selected} provider={byType[selected.provider]} />}
        </>
      )}

      <Dialog open={editing !== null} onOpenChange={(o) => !o && setEditing(null)}>
        {editing && providers.data && (
          <DialogContent
            title={editing.connection ? `Edit ${editing.connection.name}` : "Add connection"}
            description="Secrets are encrypted on the server and never sent back."
            className="max-w-xl"
          >
            <ConnectionForm
              providers={providers.data}
              connection={editing.connection}
              onSaved={(c, r) => {
                if (r) setTests((p) => ({ ...p, [c.id]: r }));
                setEditing(null);
                setSelectedId(c.id);
                conns.reload();
              }}
            />
          </DialogContent>
        )}
      </Dialog>
      <ImportUrlDialog open={urlOpen} onOpenChange={setUrlOpen} />
    </Page>
  );
}

// ---------------------------------------------------------------------------------------------
// Browser + import + sync history
// ---------------------------------------------------------------------------------------------

function ConnectionDetail({ connection, provider }: { connection: Connection; provider?: ConnectionProviderType }) {
  const canBrowse = provider?.can_browse ?? connection.connection_type !== "http";
  const [prefix, setPrefix] = useState("");
  const browse = useApi(() => (canBrowse ? api.browseConnection(connection.id, prefix) : Promise.resolve(null)), [connection.id, prefix, canBrowse]);
  const syncs = useApi(() => api.connectionSyncJobs(connection.id), [connection.id], (d) => (d?.some((j) => j.status === "running") ? 2000 : 0));
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [template, setTemplate] = useState("");
  const [collection, setCollection] = useState("");
  const [busy, setBusy] = useState<"keys" | "prefix" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);

  const crumbs = prefix.split("/").filter(Boolean);
  const go = (p: string) => {
    setPrefix(p);
    setPicked(new Set());
  };
  const objects = browse.data?.objects ?? [];
  const allOn = objects.length > 0 && objects.every((o) => picked.has(o.key));

  const doImport = async (mode: "keys" | "prefix") => {
    setBusy(mode);
    setError(null);
    setResult(null);
    try {
      const r = await api.importFromConnection(connection.id, {
        ...(mode === "keys" ? { keys: [...picked] } : { prefix }),
        template: template || undefined,
        collection_id: collection || undefined,
      });
      setResult(r);
      setPicked(new Set());
      syncs.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <Panel className="mb-6 overflow-hidden">
        <PanelHeader
          title={`Browse ${connection.name}`}
          description={
            canBrowse ? (
              <span className="flex flex-wrap items-center gap-0.5 font-mono text-code">
                <button className="hover:text-ink hover:underline" onClick={() => go("")}>
                  root
                </button>
                {crumbs.map((c, i) => (
                  <span key={i} className="flex items-center gap-0.5">
                    <ChevronRight className="h-3 w-3 text-faint" />
                    <button className={cn("hover:underline", i === crumbs.length - 1 ? "text-ink" : "hover:text-ink")} onClick={() => go(crumbs.slice(0, i + 1).join("/") + "/")}>
                      {c}
                    </button>
                  </span>
                ))}
              </span>
            ) : (
              "This connection can't be listed. Import single files with Import from URL."
            )
          }
          actions={
            canBrowse && (
              <Button size="sm" onClick={() => browse.reload()}>
                Refresh
              </Button>
            )
          }
        />
        {canBrowse && (
          <>
            {browse.loading ? (
              <Loading />
            ) : browse.error ? (
              <ErrorBanner error={browse.error} className="m-3" />
            ) : !browse.data?.prefixes.length && !objects.length ? (
              <EmptyState title="Nothing here" description={prefix ? `No objects under ${prefix}` : "The connection is empty."} />
            ) : (
              <div className="max-h-[440px] overflow-y-auto">
                <Table>
                  <thead className="sticky top-0 z-10">
                    <tr>
                      <Th className="w-0 !pr-0">
                        <Checkbox aria-label="Select all files" checked={allOn} onChange={() => setPicked(allOn ? new Set() : new Set(objects.map((o) => o.key)))} />
                      </Th>
                      <Th>Key</Th>
                      <Th className="text-right">Size</Th>
                      <Th>Modified</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {browse.data?.prefixes.map((p) => (
                      <Tr key={p} className="cursor-pointer" onClick={() => go(p)}>
                        <Td className="!pr-0" />
                        <Td>
                          <span className="flex items-center gap-2">
                            <Folder className="h-4 w-4 text-faint" strokeWidth={1.75} />
                            <Mono>{p.slice(prefix.length)}</Mono>
                          </span>
                        </Td>
                        <Td />
                        <Td />
                      </Tr>
                    ))}
                    {objects.map((o) => (
                      <Tr key={o.key} selected={picked.has(o.key)}>
                        <Td className="!pr-0">
                          <Checkbox
                            aria-label={`Select ${o.key}`}
                            checked={picked.has(o.key)}
                            onChange={() =>
                              setPicked((prev) => {
                                const n = new Set(prev);
                                if (n.has(o.key)) n.delete(o.key);
                                else n.add(o.key);
                                return n;
                              })
                            }
                          />
                        </Td>
                        <Td>
                          <span className="flex items-center gap-2">
                            <File className="h-4 w-4 text-faint" strokeWidth={1.75} />
                            <Mono className="truncate">{o.key.startsWith(prefix) ? o.key.slice(prefix.length) : o.key}</Mono>
                          </span>
                        </Td>
                        <Td className="text-right">
                          <Mono>{formatBytes(o.size)}</Mono>
                        </Td>
                        <Td className="text-small whitespace-nowrap text-muted">{o.modified ? formatDate(o.modified) : "—"}</Td>
                      </Tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            )}
            {browse.data?.truncated && <p className="border-t border-line px-4 py-2 text-xs text-muted">Showing the first {objects.length} objects. Open a folder to narrow down.</p>}
            <div className="flex flex-wrap items-end gap-3 border-t border-line bg-fill px-4 py-3">
              <Field label="Run on import" className="w-56">
                <TemplateSelect value={template} onChange={setTemplate} className="h-8 text-small" />
              </Field>
              <Field label="Collection" className="w-56">
                <CollectionSelect value={collection} onChange={setCollection} className="h-8 text-small" />
              </Field>
              <div className="ml-auto flex gap-2">
                <Button onClick={() => doImport("prefix")} disabled={!!busy} title="Import every object under the current folder">
                  {busy === "prefix" ? "Importing" : prefix ? "Import this folder" : "Import everything"}
                </Button>
                <Button variant="primary" onClick={() => doImport("keys")} disabled={!!busy || !picked.size}>
                  {busy === "keys" ? "Importing" : picked.size ? `Import ${plural(picked.size, "file")}` : "Import selected"}
                </Button>
              </div>
            </div>
            {(error || result) && (
              <div className="border-t border-line px-4 py-3">
                <ErrorBanner error={error} />
                {result && <ImportSummary result={result} />}
              </div>
            )}
          </>
        )}
      </Panel>

      <Panel className="overflow-hidden">
        <PanelHeader title="Sync history" description="Every import from this connection." />
        {syncs.loading ? (
          <Loading />
        ) : syncs.error ? (
          isUnavailable(syncs.error) ? <Unavailable what="Sync history" /> : <ErrorBanner error={syncs.error} className="m-3" />
        ) : !syncs.data?.length ? (
          <EmptyState title="No imports yet" />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Job</Th>
                <Th>Mode</Th>
                <Th>Status</Th>
                <Th className="text-right">Seen</Th>
                <Th className="text-right">Imported</Th>
                <Th className="text-right">Duplicates</Th>
                <Th className="text-right">Skipped</Th>
                <Th className="text-right">Duration</Th>
                <Th>Started</Th>
              </tr>
            </thead>
            <tbody>
              {syncs.data.map((j) => (
                <Tr key={j.id}>
                  <Td>
                    <Mono className="text-muted">{j.id}</Mono>
                  </Td>
                  <Td className="text-small text-muted">{j.mode}</Td>
                  <Td>
                    <Status status={j.status} />
                    {j.error && <div className="max-w-[16rem] truncate text-xs text-danger" title={j.error}>{j.error}</div>}
                  </Td>
                  <Td className="text-right"><Mono>{j.objects_seen}</Mono></Td>
                  <Td className="text-right"><Mono>{j.imported_count}</Mono></Td>
                  <Td className="text-right"><Mono className="text-muted">{j.duplicate_count}</Mono></Td>
                  <Td className="text-right"><Mono className={j.skipped_count ? "text-danger" : "text-muted"}>{j.skipped_count}</Mono></Td>
                  <Td className="text-right"><Mono>{formatDuration(j.started_at, j.finished_at)}</Mono></Td>
                  <Td className="text-small whitespace-nowrap text-muted">{formatDate(j.started_at)}</Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        )}
      </Panel>
    </>
  );
}

function ImportSummary({ result }: { result: ImportResult }) {
  return (
    <div className="space-y-2 text-small">
      <div className="text-ink">
        Imported <Mono>{result.imported.length}</Mono> · already stored <Mono>{result.duplicates.length}</Mono> · skipped{" "}
        <Mono className={result.skipped.length ? "text-danger" : undefined}>{result.skipped.length}</Mono>
      </div>
      {result.imported.length > 0 && (
        <ul className="flex flex-wrap gap-x-3 gap-y-1">
          {result.imported.slice(0, 12).map((d) => (
            <li key={d.id}>
              <Link href={`/documents/${d.id}`} className="text-ink underline underline-offset-2">
                {d.filename}
              </Link>
            </li>
          ))}
          {result.imported.length > 12 && <li className="text-muted">and {result.imported.length - 12} more</li>}
        </ul>
      )}
      {result.skipped.length > 0 && (
        <ul className="space-y-0.5">
          {result.skipped.slice(0, 8).map((s) => (
            <li key={s.key} className="text-danger">
              <Mono>{s.key}</Mono>: {s.reason}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Add / edit form (generated from the provider's settings_schema)
// ---------------------------------------------------------------------------------------------

function ConnectionForm({
  providers,
  connection,
  onSaved,
}: {
  providers: ConnectionProviderType[];
  connection?: Connection;
  onSaved: (c: Connection, test?: ConnectionTestResult) => void;
}) {
  const first = providers.find((p) => p.installed) ?? providers[0];
  const [type, setType] = useState(connection?.provider ?? first?.type ?? "");
  const provider = providers.find((p) => p.type === type);
  const [name, setName] = useState(connection?.name ?? "");
  const [settings, setSettings] = useState<Record<string, unknown>>(connection?.settings ?? defaultSettings(provider?.settings_schema));
  const [secrets, setSecrets] = useState<Record<string, string | null>>({});
  const [busy, setBusy] = useState<"save" | "test" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const groups = useMemo(() => {
    const m = new Map<string, ConnectionProviderType[]>();
    providers.forEach((p) => m.set(p.connection_type, [...(m.get(p.connection_type) ?? []), p]));
    return [...m.entries()];
  }, [providers]);

  const changeType = (t: string) => {
    const p = providers.find((x) => x.type === t);
    setType(t);
    setSettings(defaultSettings(p?.settings_schema));
    setSecrets({});
  };

  const submit = async (andTest: boolean) => {
    setError(null);
    if (!name.trim()) return setError("Name is required");
    const missing = missingRequired(provider?.settings_schema, settings, secrets, connection?.secrets_set);
    if (missing) return setError(missing);
    const cs = cleanSecrets(secrets);
    const body: ConnectionIn = {
      name: name.trim(),
      provider: type,
      connection_type: provider?.connection_type,
      settings,
      ...(Object.keys(cs).length ? { secrets: cs } : {}),
    };
    setBusy(andTest ? "test" : "save");
    try {
      const saved = connection ? await api.updateConnection(connection.id, body) : await api.createConnection(body);
      let r: ConnectionTestResult | undefined;
      if (andTest) {
        try {
          r = await api.testConnection(saved.id);
        } catch (e) {
          r = { ok: false, message: errorMessage(e), latency_ms: null };
        }
      }
      onSaved(saved, r);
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
          <Select value={type} onChange={(e) => changeType(e.target.value)} disabled={!!connection}>
            {groups.map(([g, list]) => (
              <optgroup key={g} label={TYPE_LABEL[g] ?? g}>
                {list.map((p) => (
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
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Invoices bucket" autoFocus />
        </Field>
      </div>
      {provider?.description && <p className="text-small text-muted">{provider.description}</p>}
      {provider && !provider.installed && provider.install_hint && <Mono className="block text-xs text-muted">{provider.install_hint}</Mono>}
      {provider && Object.keys(provider.settings_schema ?? {}).length > 0 && (
        <div className="border-t border-line pt-4">
          <SettingsFields
            idPrefix="conn"
            schema={provider.settings_schema}
            settings={settings}
            secrets={secrets}
            secretsSet={connection?.secrets_set}
            onSettings={setSettings}
            onSecrets={setSecrets}
          />
        </div>
      )}
      <ErrorBanner error={error} />
      <DialogActions>
        <Button onClick={() => submit(true)} disabled={!!busy || !type}>
          {busy === "test" ? <Loader2 className="animate-spin" /> : <FlaskConical />} Save and test
        </Button>
        <Button variant="primary" onClick={() => submit(false)} disabled={!!busy || !type}>
          {busy === "save" ? "Saving" : connection ? "Save changes" : "Create connection"}
        </Button>
      </DialogActions>
    </div>
  );
}
