"use client";

import Link from "next/link";
import { Fragment, useState } from "react";
import { ChevronRight, RotateCcw } from "lucide-react";
import { api, errorMessage, type Document, type EngineInfo, type Job } from "@/lib/api";
import { engineLabel } from "@/lib/engines";
import { cn, formatDate, formatDuration, parseDate } from "@/lib/utils";
import { Chip, Status } from "@/components/ui/chip";
import { Button } from "@/components/ui/button";
import { Mono, Table, Td, Th } from "@/components/ui/misc";

/**
 * Time the current attempt spent queued. The backend keeps `created_at` from the first enqueue and
 * resets `attempts` on a manual retry, so for retried jobs created_at→started_at is meaningless:
 * use `queued_at`/`retried_at` when the backend reports it, otherwise hide.
 */
export function queueTime(j: Job): string {
  const queuedAt = j.queued_at ?? j.retried_at ?? null;
  const retried = j.attempts > 1 || (j.status === "pending" && !!j.started_at) || !!j.retried_at;
  if (queuedAt) {
    if (!j.started_at || (parseDate(j.started_at)?.getTime() ?? 0) < (parseDate(queuedAt)?.getTime() ?? 0))
      return j.status === "pending" ? formatDuration(queuedAt, null) : "—";
    return formatDuration(queuedAt, j.started_at);
  }
  if (retried) return "—";
  if (!j.started_at) return j.status === "pending" ? formatDuration(j.created_at, null) : "—";
  return formatDuration(j.created_at, j.started_at);
}

/** Provider label, or null when the engine has no providers (the backend reports "default"). */
export function providerLabel(j: Job, engines?: EngineInfo[]): string | null {
  if (!j.provider) return null;
  const e = engines?.find((x) => x.engine_id === j.engine_id);
  if (e && e.providers.length === 0) return null;
  if (!e && j.provider === "default") return null;
  return j.provider;
}

export function JobsTable({
  jobs,
  engines,
  documents,
  showDocument = true,
  onChanged,
  compact = false,
}: {
  jobs: Job[];
  engines?: EngineInfo[];
  documents?: Document[];
  showDocument?: boolean;
  onChanged?: () => void;
  compact?: boolean;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [retrying, setRetrying] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const toggle = (id: string) =>
    setExpanded((prev) => {
      const n = new Set(prev);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const retry = async (id: string) => {
    setRetrying(id);
    try {
      await api.retryJob(id);
      setErrors((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
      onChanged?.();
    } catch (e) {
      setErrors((prev) => ({ ...prev, [id]: errorMessage(e) }));
    } finally {
      setRetrying(null);
    }
  };

  const cols = 5 + (showDocument ? 1 : 0) + (compact ? 0 : 3);

  return (
    <Table>
      <thead>
        <tr>
          <Th className="w-8 !pr-0" />
          <Th>Engine</Th>
          {showDocument && <Th>Document</Th>}
          <Th>Status</Th>
          {!compact && <Th className="text-right">Attempts</Th>}
          {!compact && <Th className="text-right">Queued</Th>}
          <Th className="text-right">Run time</Th>
          {!compact && <Th className="hidden xl:table-cell">Created</Th>}
          <Th className="w-0" />
        </tr>
      </thead>
      <tbody>
        {jobs.map((j) => {
          const open = expanded.has(j.id);
          const doc = documents?.find((d) => d.id === j.document_id);
          const provider = providerLabel(j, engines);
          return (
            <Fragment key={j.id}>
              <tr
                onClick={(e) => {
                  // Whole row toggles details, except when clicking links / buttons inside it.
                  if ((e.target as HTMLElement).closest("a,button,input")) return;
                  toggle(j.id);
                }}
                className={cn(
                  "cursor-pointer transition-colors hover:bg-fill",
                  open && "bg-fill [&>td:first-child]:shadow-[inset_2px_0_0_var(--color-signal)]",
                )}
              >
                <Td className="!pr-0">
                  <button
                    onClick={() => toggle(j.id)}
                    className="flex h-5 w-5 items-center justify-center rounded-sm text-faint hover:text-ink"
                    aria-label={open ? "Hide details" : "Show details"}
                    aria-expanded={open}
                  >
                    <ChevronRight className={cn("h-4 w-4 transition-transform", open && "rotate-90")} />
                  </button>
                </Td>
                <Td>
                  <div className="flex items-baseline gap-2 whitespace-nowrap">
                    <span className="font-medium">{engineLabel(engines, j.engine_id)}</span>
                    {provider && <span className="text-small text-muted">{provider}</span>}
                  </div>
                  {!compact && j.node_id && <div className="font-mono text-xs text-faint">node {j.node_id}</div>}
                </Td>
                {showDocument && (
                  <Td className="max-w-[18rem]">
                    <Link href={`/documents/${j.document_id}`} className="block truncate text-ink underline-offset-2 hover:underline">
                      {doc?.filename ?? <Mono className="text-muted">{j.document_id}</Mono>}
                    </Link>
                  </Td>
                )}
                <Td>
                  <Status status={j.status} />
                  {j.error && !open && <div className="max-w-[20rem] truncate text-xs text-danger">{j.error.split("\n")[0]}</div>}
                </Td>
                {!compact && (
                  <Td className="text-right">
                    <Mono className="text-muted">
                      {j.attempts}/{j.max_attempts}
                    </Mono>
                  </Td>
                )}
                {!compact && (
                  <Td className="text-right">
                    <Mono className="text-muted">{queueTime(j)}</Mono>
                  </Td>
                )}
                <Td className="text-right">
                  <Mono>{j.started_at && j.status !== "pending" ? formatDuration(j.started_at, j.finished_at) : "—"}</Mono>
                </Td>
                {!compact && <Td className="hidden text-small whitespace-nowrap text-muted xl:table-cell">{formatDate(j.created_at)}</Td>}
                <Td className="text-right">
                  {j.status === "failed" && (
                    <Button size="sm" onClick={() => retry(j.id)} disabled={retrying === j.id}>
                      <RotateCcw /> Retry
                    </Button>
                  )}
                </Td>
              </tr>
              {(open || errors[j.id]) && (
                <tr className="bg-fill">
                  <td colSpan={cols} className="border-b border-line px-4 py-3 shadow-[inset_2px_0_0_var(--color-signal)]">
                    {errors[j.id] && <div className="mb-2 text-small text-danger">Retry failed: {errors[j.id]}</div>}
                    {open && <JobDetails job={j} />}
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </Table>
  );
}

function JobDetails({ job }: { job: Job }) {
  const finished = parseDate(job.finished_at);
  const rows: [string, React.ReactNode][] = [
    ["Job", <Mono key="id">{job.id}</Mono>],
    ...(job.workflow_execution_id ? [["Execution", <Mono key="ex">{job.workflow_execution_id}</Mono>] as [string, React.ReactNode]] : []),
    ...(job.depends_on.length ? [["Depends on", <Mono key="dep">{job.depends_on.join(", ")}</Mono>] as [string, React.ReactNode]] : []),
    ["Engine version", <Mono key="v">{job.engine_version ?? "—"}</Mono>],
    ["Started", formatDate(job.started_at)],
    ["Finished", finished ? formatDate(job.finished_at) : "—"],
  ];
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div className="min-w-0">
        <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-1 text-small">
          {rows.map(([k, v]) => (
            <Fragment key={k}>
              <dt className="text-muted">{k}</dt>
              <dd className="min-w-0 break-all text-ink">{v}</dd>
            </Fragment>
          ))}
        </dl>
        {job.result?.artifact_ids && job.result.artifact_ids.length > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-1">
            <span className="mr-1 text-small text-muted">Artifacts</span>
            {job.result.artifact_ids.map((a) => (
              <Chip key={a} mono>
                {a}
              </Chip>
            ))}
          </div>
        )}
        {job.error && (
          <pre className="mt-3 max-h-48 overflow-auto rounded-md border border-danger/40 bg-surface p-2 font-mono text-xs whitespace-pre-wrap text-danger">
            {job.error}
          </pre>
        )}
      </div>
      <div className="min-w-0 space-y-2">
        <div>
          <div className="mb-1 text-small text-muted">Config</div>
          <pre className="max-h-40 overflow-auto rounded-md border border-line bg-surface p-2 font-mono text-xs">{JSON.stringify(job.config ?? {}, null, 2)}</pre>
        </div>
        {job.result && (
          <div>
            <div className="mb-1 text-small text-muted">Result</div>
            <pre className="max-h-48 overflow-auto rounded-md border border-line bg-surface p-2 font-mono text-xs">{JSON.stringify(job.result, null, 2)}</pre>
          </div>
        )}
      </div>
    </div>
  );
}
