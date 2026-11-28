"use client";

import { useEffect, useState } from "react";
import { Check, Copy, ExternalLink, KeyRound, Plus } from "lucide-react";
import { api, errorMessage, getWorkspaceId, isUnavailable, type ApiKeyCreated } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { formatDate, timeAgo } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions, DialogContent } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/form";
import { Panel, PanelHeader } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Page, PageHeader, Table, Td, Th, Tr, Unavailable } from "@/components/ui/misc";

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      size="sm"
      variant="ghost"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
        } catch {
          /* clipboard blocked (non-secure origin); the text is still selectable */
        }
        setDone(true);
        setTimeout(() => setDone(false), 1500);
      }}
    >
      {done ? <Check /> : <Copy />} {done ? "Copied" : label}
    </Button>
  );
}

function Code({ title, code }: { title: string; code: string }) {
  return (
    <div className="overflow-hidden rounded-md border border-line">
      <div className="flex h-9 items-center justify-between border-b border-line bg-fill pr-1 pl-3">
        <span className="text-small font-medium text-ink">{title}</span>
        <CopyButton text={code} />
      </div>
      <pre className="overflow-x-auto bg-surface px-3 py-2.5 font-mono text-xs leading-5 text-ink">{code}</pre>
    </div>
  );
}

export default function DevelopersPage() {
  const keys = useApi(() => api.listApiKeys(), []);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [origin, setOrigin] = useState("http://localhost:3000");
  const [ws, setWs] = useState("default");
  useEffect(() => {
    const t = setTimeout(() => {
      setOrigin(window.location.origin);
      setWs(getWorkspaceId());
    }, 0);
    return () => clearTimeout(t);
  }, []);

  const unavailable = keys.error && isUnavailable(keys.error);
  const base = `${origin}/api/v1`;
  const auth = `\\\n  -H "Authorization: Bearer $PRODOC_KEY" \\\n  -H "X-Workspace-Id: ${ws}"`;

  const revoke = async (id: string, name: string) => {
    if (!confirm(`Revoke the key “${name}”? Clients using it stop working immediately.`)) return;
    setError(null);
    try {
      await api.revokeApiKey(id);
      keys.reload();
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  const sorted = [...(keys.data ?? [])].sort((a, b) => Number(b.active) - Number(a.active) || (a.created_at < b.created_at ? 1 : -1));

  return (
    <Page>
      <PageHeader
        title="API & keys"
        description="Call ProDoc from scripts and services. Keys are scoped to the workspace they were created in."
        actions={
          <>
            <a href="/docs" target="_blank" rel="noreferrer" className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong bg-surface px-3 text-sm font-medium text-ink hover:bg-fill">
              API reference <ExternalLink className="h-4 w-4" />
            </a>
            {!unavailable && (
              <Button variant="primary" onClick={() => setCreating(true)}>
                <Plus /> New key
              </Button>
            )}
          </>
        }
      />

      <ErrorBanner error={error ?? (unavailable ? null : keys.error)} className="mb-4" />

      <Panel className="mb-8 overflow-hidden">
        <PanelHeader title="Keys" description="The secret is shown once, when the key is created. Store it in your secret manager." />
        {unavailable ? (
          <Unavailable what="API keys" />
        ) : keys.loading ? (
          <Loading />
        ) : !sorted.length ? (
          <EmptyState
            icon={<KeyRound />}
            title="No API keys"
            action={
              <Button variant="primary" onClick={() => setCreating(true)}>
                New key
              </Button>
            }
          />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Name</Th>
                <Th>Key</Th>
                <Th>Scopes</Th>
                <Th>Created</Th>
                <Th>Last used</Th>
                <Th>State</Th>
                <Th className="w-0" />
              </tr>
            </thead>
            <tbody>
              {sorted.map((k) => (
                <Tr key={k.id} className={k.active ? undefined : "text-faint"}>
                  <Td className={k.active ? "font-medium" : "text-muted"}>{k.name}</Td>
                  <Td>
                    <Mono className="text-muted">{k.prefix ? `${k.prefix}…` : k.id}</Mono>
                  </Td>
                  <Td className="text-small text-muted">{k.scopes?.length && !k.scopes.includes("*") ? k.scopes.join(", ") : "All"}</Td>
                  <Td className="text-small whitespace-nowrap text-muted">{formatDate(k.created_at)}</Td>
                  <Td className="text-small whitespace-nowrap text-muted">{k.last_used_at ? timeAgo(k.last_used_at) : "Never"}</Td>
                  <Td className="text-small whitespace-nowrap">
                    {k.active ? <span className="text-ink">Active</span> : <span className="text-faint">Revoked {k.revoked_at ? timeAgo(k.revoked_at) : ""}</span>}
                  </Td>
                  <Td>
                    {k.active && (
                      <Button size="sm" variant="danger-ghost" onClick={() => revoke(k.id, k.name)}>
                        Revoke
                      </Button>
                    )}
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        )}
      </Panel>

      <Panel>
        <PanelHeader title="Reference" description="Every request needs the key and the workspace header. Responses are JSON." />
        <div className="grid gap-6 p-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <dl className="space-y-4 text-small">
            <div>
              <dt className="text-muted">Base URL</dt>
              <dd className="mt-1 flex items-center gap-1">
                <Mono className="break-all text-ink">{base}</Mono>
                <CopyButton text={base} label="" />
              </dd>
            </div>
            <div>
              <dt className="text-muted">Authentication</dt>
              <dd className="mt-1 text-ink">
                <Mono>Authorization: Bearer pdk_…</Mono>
                <p className="mt-1 text-muted">A missing, wrong or revoked key returns 401.</p>
              </dd>
            </div>
            <div>
              <dt className="text-muted">Workspace</dt>
              <dd className="mt-1 text-ink">
                <Mono>X-Workspace-Id: {ws}</Mono>
                <p className="mt-1 text-muted">Must match the key&apos;s workspace, otherwise 403.</p>
              </dd>
            </div>
            <div>
              <dt className="text-muted">Interactive docs</dt>
              <dd className="mt-1">
                <a href="/docs" target="_blank" rel="noreferrer" className="text-ink underline underline-offset-2">
                  /docs
                </a>{" "}
                <span className="text-muted">and</span>{" "}
                <a href="/openapi.json" target="_blank" rel="noreferrer" className="text-ink underline underline-offset-2">
                  /openapi.json
                </a>
              </dd>
            </div>
          </dl>
          <div className="min-w-0 space-y-4">
            <Code
              title="Upload a file and run a template"
              code={`export PRODOC_KEY=pdk_...\ncurl -X POST ${base}/documents ${auth} \\\n  -F file=@invoice.pdf \\\n  -F template=document_intake`}
            />
            <Code title="Poll the workflow execution" code={`curl ${base}/executions/$EXECUTION_ID ${auth}`} />
            <Code title="Fetch the document model" code={`curl ${base}/documents/$DOCUMENT_ID/model ${auth}`} />
            <Code title="Download an artifact" code={`curl -L ${base}/artifacts/$ARTIFACT_ID/download ${auth} \\\n  -o output.bin`} />
          </div>
        </div>
      </Panel>

      <Dialog
        open={creating}
        onOpenChange={(o) => {
          setCreating(o);
          if (!o) setCreated(null);
        }}
      >
        {creating && (
          <DialogContent title={created ? "Key created" : "New API key"} description={created ? undefined : "Name the key after the service that will use it."}>
            {created ? (
              <CreatedKey created={created} onDone={() => (setCreating(false), setCreated(null))} />
            ) : (
              <NewKeyForm
                onCreated={(k) => {
                  setCreated(k);
                  keys.reload();
                }}
                onCancel={() => setCreating(false)}
              />
            )}
          </DialogContent>
        )}
      </Dialog>
    </Page>
  );
}

function NewKeyForm({ onCreated, onCancel }: { onCreated: (k: ApiKeyCreated) => void; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    if (!name.trim()) return setError("Name is required");
    setBusy(true);
    setError(null);
    try {
      onCreated(await api.createApiKey({ name: name.trim() }));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <Field label="Name" htmlFor="key-name">
        <Input id="key-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. ingestion-worker" autoFocus />
      </Field>
      <ErrorBanner error={error} className="mt-3" />
      <DialogActions>
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button variant="primary" type="submit" disabled={busy}>
          {busy ? "Creating" : "Create key"}
        </Button>
      </DialogActions>
    </form>
  );
}

function CreatedKey({ created, onDone }: { created: ApiKeyCreated; onDone: () => void }) {
  return (
    <div>
      <p className="text-sm text-ink">
        Copy the secret for <span className="font-medium">{created.name}</span> now. It won&apos;t be shown again.
      </p>
      <div className="mt-3 flex items-center gap-2 rounded-md border border-signal px-3 py-2">
        <Mono className="min-w-0 flex-1 break-all text-ink select-all">{created.secret}</Mono>
        <CopyButton text={created.secret} />
      </div>
      <DialogActions>
        <Button variant="primary" onClick={onDone}>
          I&apos;ve stored it
        </Button>
      </DialogActions>
    </div>
  );
}
