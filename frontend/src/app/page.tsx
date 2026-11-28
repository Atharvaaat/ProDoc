"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { api, isActive, type Document } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { engineLabel } from "@/lib/engines";
import { formatDuration, timeAgo } from "@/lib/utils";
import { Panel, PanelHeader, Readout } from "@/components/ui/panel";
import { Status } from "@/components/ui/chip";
import { EmptyState, ErrorBanner, Loading, Mono, Page, PageHeader } from "@/components/ui/misc";
import { UploadDropzone } from "@/components/upload-dropzone";
import { providerLabel } from "@/components/jobs-table";

function MoreLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="inline-flex items-center gap-1 text-small text-muted hover:text-ink">
      {children} <ArrowRight className="h-3.5 w-3.5" />
    </Link>
  );
}

export default function OverviewPage() {
  const jobs = useApi(() => api.listJobs({ limit: 7 }), [], (d) => (d?.items.some((j) => isActive(j.status)) ? 2000 : 10000));
  const stats = useApi(() => api.stats(), [], 5000);
  const docs = useApi(() => api.listDocuments(200, 0), []);
  const engines = useApi(() => api.listEngines(), []);
  const workflows = useApi(() => api.listWorkflows(), []);

  const docById = (id: string) => docs.data?.items.find((d) => d.id === id);

  const onUploaded = (doc: Document) => {
    stats.reload();
    docs.reload();
    jobs.reload();
    // Uploading with a template saves a workflow for it; refresh so the list isn't stale.
    if (doc.execution_id) workflows.reload();
  };

  const s = stats.data;
  const wfs = [...(workflows.data ?? [])].sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1));

  return (
    <Page>
      <PageHeader title="Overview" description="Documents in this workspace and what the engines are doing with them." />

      <ErrorBanner error={stats.error} className="mb-4" />

      <Readout
        className="mb-6"
        figures={[
          { label: "Documents", value: s?.documents ?? "—" },
          { label: "Processed", value: s?.processed ?? "—" },
          { label: "Running jobs", value: s?.running_jobs ?? "—", signal: (s?.running_jobs ?? 0) > 0 },
          { label: "Saved workflows", value: s?.workflows ?? "—" },
        ]}
      />

      <div className="mb-6 grid items-start gap-6 lg:grid-cols-3">
        <Panel className="lg:col-span-2">
          <PanelHeader title="Intake" description="Store files and optionally run a workflow template on each one." actions={<MoreLink href="/documents">Documents</MoreLink>} />
          <div className="p-4">
            <UploadDropzone onUploaded={onUploaded} />
          </div>
        </Panel>

        <Panel className="flex min-h-0 flex-col">
          <PanelHeader title="Recent jobs" actions={<MoreLink href="/jobs">All jobs</MoreLink>} />
          {jobs.loading ? (
            <Loading />
          ) : jobs.error ? (
            <ErrorBanner error={jobs.error} className="m-3" />
          ) : !jobs.data?.items.length ? (
            <EmptyState title="No jobs yet" description="Upload a document with a template, or run an engine from a document." />
          ) : (
            <ul className="divide-y divide-line">
              {jobs.data.items.map((j) => {
                const d = docById(j.document_id);
                const provider = providerLabel(j, engines.data);
                return (
                  <li key={j.id}>
                    <Link href={`/documents/${j.document_id}`} className="flex items-center gap-3 px-4 py-2 hover:bg-fill">
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm text-ink">{d?.filename ?? j.document_id}</div>
                        <div className="truncate text-xs text-muted">
                          {engineLabel(engines.data, j.engine_id)}
                          {provider ? ` · ${provider}` : ""} · {timeAgo(j.created_at)}
                        </div>
                      </div>
                      <div className="flex shrink-0 flex-col items-end">
                        <Status status={j.status} />
                        {j.started_at && j.status !== "pending" && <Mono className="text-xs text-faint">{formatDuration(j.started_at, j.finished_at)}</Mono>}
                      </div>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>

      <Panel>
        <PanelHeader title="Saved workflows" description="Pipelines saved in Studio or created by uploading with a template." actions={<MoreLink href="/studio">Open Studio</MoreLink>} />
        {workflows.loading ? (
          <Loading />
        ) : !wfs.length ? (
          <EmptyState title="No saved workflows" description="Design one in Studio or start from a template." />
        ) : (
          <ul className="divide-y divide-line">
            {wfs.slice(0, 8).map((w) => (
              <li key={w.id}>
                <Link href={`/studio?workflow=${w.id}`} className="grid grid-cols-[minmax(0,16rem)_minmax(0,1fr)_auto] items-center gap-4 px-4 py-2.5 hover:bg-fill">
                  <span className="truncate text-sm font-medium text-ink">{w.name}</span>
                  <Mono className="truncate text-muted">{w.definition?.nodes?.map((n) => n.engine).join(" → ")}</Mono>
                  <span className="text-small whitespace-nowrap text-faint">
                    v{w.version} · {timeAgo(w.updated_at)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </Page>
  );
}
