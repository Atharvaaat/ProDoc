"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Eye, Play } from "lucide-react";
import { api, errorMessage, isActive, isUnavailable, type ArtifactRow, type Document, type Job, type ModuleSummary } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { formatBytes, humanize, plural, timeAgo } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Chip, Status } from "@/components/ui/chip";
import { Checkbox } from "@/components/ui/form";
import { Bars, Panel, PanelHeader, Readout } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Notice, Page, PageHeader, Table, Td, Th, Tr, Unavailable } from "@/components/ui/misc";
import { DocIcon } from "@/components/doc-icon";
import { JobsTable } from "@/components/jobs-table";
import { useOcrOptions } from "@/components/ocr-provider-select";
import { EngineConfigFields, defaultSpec, finalizeSpec, formatsFor, type RunSpec } from "@/components/engine-forms";
import { ArtifactDownload } from "@/components/workspace/panels";

export interface ModuleDef {
  id: string;
  title: string;
  description: string;
  /** Engine the Run action uses. */
  engine: string;
  /** Workspace tab to open from a document row. */
  tab?: string;
  /** Engines whose artifacts count as this module's outputs. */
  outputEngines: string[];
  outputsTitle: string;
  outputsDescription: string;
}

export const MODULES: Record<string, ModuleDef> = {
  ocr: {
    id: "ocr",
    title: "OCR & extraction",
    description: "Extract text, layout and tables into the document model. Scanned pages go through an OCR provider.",
    engine: "ocr",
    tab: "text",
    outputEngines: ["ocr"],
    outputsTitle: "Extraction outputs",
    outputsDescription: "Document models and markdown written by the extraction engine.",
  },
  pii: {
    id: "pii",
    title: "PII & redaction",
    description: "Detect personal data in documents and transcripts, review it, and produce redacted copies.",
    engine: "pii",
    tab: "pii",
    outputEngines: ["redact", "pii"],
    outputsTitle: "Redacted files and reports",
    outputsDescription: "Redaction runs from a document's PII tab after review.",
  },
  translation: {
    id: "translation",
    title: "Translation",
    description: "Translate documents and transcripts block by block, keeping the original layout where possible.",
    engine: "translate",
    tab: "text",
    outputEngines: ["translate"],
    outputsTitle: "Translated outputs",
    outputsDescription: "Translated text, markdown, documents and subtitles under translation/.",
  },
  vision: {
    id: "vision",
    title: "Vision",
    description: "Detect and count objects, find faces and charts, describe pages and export embedded images.",
    engine: "vision",
    tab: "vision",
    outputEngines: ["vision"],
    outputsTitle: "Detections and annotated files",
    outputsDescription: "Detection reports, CSV tables, annotated documents and extracted images under visual/.",
  },
  media: {
    id: "media",
    title: "Audio & video",
    description: "Transcribe speech with timestamps, generate subtitles and extract video frames.",
    engine: "media",
    tab: "transcript",
    outputEngines: ["media"],
    outputsTitle: "Transcripts and frames",
    outputsDescription: "Preview transcripts here; open a document to play it alongside its segments.",
  },
  conversion: {
    id: "conversion",
    title: "Conversion",
    description: "Export to DOCX, Markdown, HTML, JSON, EPUB, text or searchable PDF, and convert office files to PDF.",
    engine: "convert",
    tab: "artifacts",
    outputEngines: ["convert"],
    outputsTitle: "Converted files",
    outputsDescription: "Every produced file, newest first.",
  },
};

type DocStatus = { status: string; job: Job } | null;

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function asCounts(v: unknown): [string, number][] {
  if (!v || typeof v !== "object" || Array.isArray(v)) return [];
  return Object.entries(v as Record<string, unknown>)
    .filter(([, n]) => typeof n === "number")
    .map(([k, n]) => [k, n as number] as [string, number])
    .sort((a, b) => b[1] - a[1]);
}

/** Module-specific figures from `extra` (pii / ocr), plus generic numbers for anything else. */
function ExtraSection({ module, summary }: { module: ModuleDef; summary: ModuleSummary }) {
  const raw = summary.extra ?? {};
  // Accept either extra = {...} or extra = {[module]: {...}}.
  const ex = (raw[module.id] && typeof raw[module.id] === "object" ? raw[module.id] : raw) as Record<string, unknown>;
  if (module.id === "pii") {
    const rows = asCounts(ex.entities_by_type);
    return (
      <Panel className="mb-6">
        <PanelHeader
          title="Entities by type"
          description={
            <>
              {num(ex.documents_with_pii) ?? 0} of {num(ex.documents_scanned) ?? summary.documents_processed} scanned documents contain personal data ·{" "}
              {num(ex.redacted_documents) ?? 0} redacted
              {ex.truncated ? " · counts truncated" : ""}
            </>
          }
        />
        <div className="px-4 py-4">
          {rows.length ? (
            <Bars rows={rows.map(([k, n]) => ({ key: k, label: humanize(k.toLowerCase()), value: n }))} labelWidth="11rem" />
          ) : (
            <p className="text-small text-muted">No entities found yet.</p>
          )}
        </div>
      </Panel>
    );
  }
  if (module.id === "ocr") {
    const total = num(ex.pages_total);
    const ocred = num(ex.pages_ocred);
    const providers = asCounts(ex.providers_used);
    if (total == null && !providers.length) return null;
    return (
      <Panel className="mb-6">
        <PanelHeader title="Pages" description={total != null ? `${ocred ?? 0} of ${total} pages needed OCR; the rest had a text layer.` : undefined} />
        <div className="grid gap-6 px-4 py-4 md:grid-cols-2">
          {total != null && (
            <div>
              <div className="mb-2 text-small text-muted">OCR coverage</div>
              <div className="h-2 bg-fill">
                <div className="h-2 bg-signal" style={{ width: `${total ? Math.max(1, ((ocred ?? 0) / total) * 100) : 0}%` }} />
              </div>
              <div className="mt-1.5 font-mono text-code text-ink tabular-nums">
                {ocred ?? 0} / {total}
              </div>
            </div>
          )}
          <div>
            <div className="mb-2 text-small text-muted">Providers used</div>
            {providers.length ? <Bars rows={providers.map(([k, n]) => ({ key: k, label: k, value: n }))} labelWidth="9rem" /> : <p className="text-small text-faint">None yet.</p>}
          </div>
        </div>
      </Panel>
    );
  }
  const nums = Object.entries(ex).filter(([, v]) => typeof v === "number");
  if (!nums.length) return null;
  return (
    <Readout className="mb-6" figures={nums.slice(0, 5).map(([k, v]) => ({ label: humanize(k), value: v as number }))} />
  );
}

const TEXT_FORMATS = new Set(["txt", "md", "markdown", "srt", "vtt", "json", "csv", "html"]);

function OutputPreview({ artifact }: { artifact: ArtifactRow }) {
  const r = useApi(async () => (await api.blob(api.artifactDownloadUrl(artifact))).text(), [artifact.id]);
  if (r.loading) return <Loading className="py-6" />;
  if (r.error) return <ErrorBanner error={r.error} className="m-3" />;
  const text = r.data ?? "";
  return (
    <pre className="max-h-72 overflow-auto border-t border-line bg-fill px-4 py-3 font-mono text-xs whitespace-pre-wrap text-ink">
      {text.length > 8000 ? `${text.slice(0, 8000)}\n…` : text || "Empty file"}
    </pre>
  );
}

function OutputsPanel({ module }: { module: ModuleDef }) {
  const [preview, setPreview] = useState<string | null>(null);
  const [dlError, setDlError] = useState<string | null>(null);
  const out = useApi(async () => {
    const pages = await Promise.all(module.outputEngines.map((e) => api.searchArtifacts({ engine_id: e, limit: 40 })));
    return pages
      .flatMap((p) => p.items)
      .filter((a) => module.id !== "ocr" || a.artifact_type !== "page_image")
      .sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
      .slice(0, 40);
  }, [module.id]);

  return (
    <Panel className="overflow-hidden">
      <PanelHeader title={module.outputsTitle} description={module.outputsDescription} />
      <ErrorBanner error={dlError} className="m-3" />
      {out.loading ? (
        <Loading />
      ) : out.error ? (
        isUnavailable(out.error, true) ? <Unavailable what="Artifact search" /> : <ErrorBanner error={out.error} className="m-3" />
      ) : !out.data?.length ? (
        <EmptyState title="No outputs yet" description="Run the engine on a document to produce files here." />
      ) : (
        <ul className="divide-y divide-line">
          {out.data.map((a) => {
            const canPreview = TEXT_FORMATS.has(a.format) && a.size_bytes < 2_000_000;
            const open = preview === a.id;
            return (
              <li key={a.id}>
                <div className="flex items-center gap-3 px-4 py-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm text-ink">{a.path.split("/").slice(-1)[0]}</span>
                      <Chip mono>{a.format}</Chip>
                    </div>
                    <div className="truncate text-xs text-muted">
                      <Link href={`/documents/${a.document_id}?tab=artifacts`} className="hover:text-ink hover:underline">
                        {a.document_filename ?? a.document_id}
                      </Link>{" "}
                      · {humanize(a.artifact_type)} · <span className="font-mono">{formatBytes(a.size_bytes)}</span> · {timeAgo(a.created_at)}
                    </div>
                  </div>
                  {canPreview && (
                    <Button size="sm" variant={open ? "secondary" : "ghost"} onClick={() => setPreview(open ? null : a.id)}>
                      <Eye /> {open ? "Hide" : "Preview"}
                    </Button>
                  )}
                  <ArtifactDownload artifact={a} onError={setDlError} />
                </div>
                {open && <OutputPreview artifact={a} />}
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

export function ModulePage({ module }: { module: ModuleDef }) {
  const summary = useApi(
    () => api.moduleSummary(module.id),
    [module.id],
    (d) => (d && (d.jobs.running > 0 || d.jobs.pending > 0) ? 2500 : 15000),
  );
  const engines = useApi(() => api.listEngines(), []);
  const docs = useApi(() => api.listDocuments(500, 0), []);
  const engineIds = summary.data?.engine_ids?.length ? summary.data.engine_ids : [module.engine];
  const jobs = useApi(
    async () => (await api.listJobs({ limit: 500 })).items.filter((j) => engineIds.includes(j.engine_id)),
    [engineIds.join(",")],
    (d) => (d?.some((j) => isActive(j.status)) ? 2000 : 0),
  );
  const ocrOpts = useOcrOptions();
  const engine = engines.data?.find((e) => e.engine_id === module.engine);

  const [spec, setSpec] = useState<RunSpec>(() => defaultSpec(module.engine));
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [runErrors, setRunErrors] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);

  // Documents this engine accepts.
  const applicable = useMemo(() => {
    const kinds = engine?.input_types;
    const list = docs.data?.items ?? [];
    if (!kinds || kinds.includes("*")) return list;
    return list.filter((d) => kinds.includes(d.kind));
  }, [docs.data, engine]);

  // Latest job per document across the module's engines.
  const statusByDoc = useMemo(() => {
    const m = new Map<string, DocStatus>();
    for (const j of jobs.data ?? []) {
      const cur = m.get(j.document_id);
      if (!cur || cur.job.created_at < j.created_at) m.set(j.document_id, { status: j.status, job: j });
    }
    return m;
  }, [jobs.data]);

  if (summary.error && isUnavailable(summary.error)) {
    return (
      <Page>
        <PageHeader title={module.title} description={module.description} />
        <Panel>
          <Unavailable />
        </Panel>
      </Page>
    );
  }

  const runOn = async (targets: Document[]) => {
    const f = finalizeSpec(module.engine, spec);
    if (typeof f === "string") {
      setRunErrors([f]);
      return;
    }
    let provider = f.provider;
    if (module.engine === "ocr" && !provider) provider = ocrOpts.integrations?.find((i) => i.is_default && i.enabled)?.id ?? "auto";
    setBusy(targets.length === 1 ? targets[0].id : "bulk");
    setRunErrors([]);
    setNotice(null);
    const errors: string[] = [];
    let started = 0;
    for (const d of targets) {
      if (module.engine === "convert" && !formatsFor(d.kind).some(([x]) => x === f.config.format)) {
        errors.push(`${d.filename}: ${String(f.config.format)} isn't available for ${d.kind} documents`);
        continue;
      }
      try {
        await api.process(module.engine, { document_id: d.id, provider, config: f.config });
        started++;
      } catch (e) {
        errors.push(`${d.filename}: ${errorMessage(e)}`);
      }
    }
    setRunErrors(errors);
    if (started) setNotice(`Started ${plural(started, "job")}.`);
    setBusy(null);
    setSelected(new Set());
    jobs.reload();
    summary.reload();
  };

  const s = summary.data;
  const allOn = applicable.length > 0 && applicable.every((d) => selected.has(d.id));
  const docTab = module.tab ? `?tab=${module.tab}` : "";

  return (
    <Page>
      <PageHeader title={module.title} description={module.description} />

      <ErrorBanner error={summary.error} className="mb-4" />

      <Readout
        className="mb-6"
        figures={[
          { label: "Documents", value: s?.documents_total ?? "—" },
          { label: "Processed", value: s?.documents_processed ?? "—" },
          { label: "Not processed", value: s ? (s.documents_unprocessed ?? s.documents_pending) : "—" },
          { label: "Running jobs", value: s ? s.jobs.running + s.jobs.pending : "—", signal: !!s && s.jobs.running + s.jobs.pending > 0 },
          { label: "Failed jobs", value: s?.jobs.failed ?? "—" },
        ]}
      />

      {s && <ExtraSection module={module} summary={s} />}

      <div className="mb-6 grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Panel className="min-w-0 overflow-hidden">
          <PanelHeader
            title="Documents"
            description={engine ? `Accepts ${engine.input_types.join(", ")}` : undefined}
            actions={
              <Button variant="primary" size="sm" disabled={!selected.size || !!busy || !engine} onClick={() => runOn(applicable.filter((d) => selected.has(d.id)))}>
                <Play /> {busy === "bulk" ? "Starting" : selected.size ? `Run on ${selected.size} selected` : "Run on selected"}
              </Button>
            }
          />
          {(runErrors.length > 0 || notice) && (
            <div className="space-y-2 border-b border-line p-3">
              {runErrors.length > 0 && <ErrorBanner error={runErrors.join("\n")} className="whitespace-pre-line" />}
              <Notice>{notice}</Notice>
            </div>
          )}
          {docs.loading ? (
            <Loading />
          ) : !applicable.length ? (
            <EmptyState
              title="No documents for this module"
              description={engine ? `Upload ${engine.input_types.join(", ")} files to process them here.` : "Upload documents to process them here."}
              action={
                <Link href="/documents" className="text-small text-ink underline underline-offset-2">
                  Go to documents
                </Link>
              }
            />
          ) : (
            <div className="max-h-[560px] overflow-y-auto">
              <Table>
                <thead className="sticky top-0 z-10">
                  <tr>
                    <Th className="w-0 !pr-0">
                      <Checkbox aria-label="Select all" checked={allOn} onChange={() => setSelected(allOn ? new Set() : new Set(applicable.map((d) => d.id)))} />
                    </Th>
                    <Th>Name</Th>
                    <Th>Status</Th>
                    <Th>Last run</Th>
                    <Th className="w-0" />
                  </tr>
                </thead>
                <tbody>
                  {applicable.map((d) => {
                    const st = statusByDoc.get(d.id);
                    return (
                      <Tr key={d.id} selected={selected.has(d.id)}>
                        <Td className="!pr-0">
                          <Checkbox
                            aria-label={`Select ${d.filename}`}
                            checked={selected.has(d.id)}
                            onChange={() =>
                              setSelected((prev) => {
                                const n = new Set(prev);
                                if (n.has(d.id)) n.delete(d.id);
                                else n.add(d.id);
                                return n;
                              })
                            }
                          />
                        </Td>
                        <Td className="max-w-[22rem]">
                          <Link href={`/documents/${d.id}${docTab}`} className="flex items-center gap-2.5">
                            <DocIcon kind={d.kind} />
                            <span className="min-w-0 truncate hover:underline hover:underline-offset-2">{d.filename}</span>
                          </Link>
                        </Td>
                        <Td>{st ? <Status status={st.status} /> : <span className="text-small text-faint">Not run</span>}</Td>
                        <Td className="text-small whitespace-nowrap text-muted">
                          {st ? (
                            <>
                              {timeAgo(st.job.created_at)}
                              {st.job.engine_id !== module.engine && <Mono className="ml-1.5 text-faint">{st.job.engine_id}</Mono>}
                            </>
                          ) : (
                            "—"
                          )}
                        </Td>
                        <Td>
                          <Button size="sm" onClick={() => runOn([d])} disabled={!!busy || !engine || (st && isActive(st.status) && st.job.engine_id === module.engine) || false}>
                            {busy === d.id ? "Starting" : "Run"}
                          </Button>
                        </Td>
                      </Tr>
                    );
                  })}
                </tbody>
              </Table>
            </div>
          )}
        </Panel>

        <Panel className="lg:sticky lg:top-6">
          <PanelHeader title="Run configuration" description={engine ? <Mono className="text-faint">{engine.engine_id} v{engine.version}</Mono> : undefined} />
          <div className="p-4">
            {engines.loading ? (
              <Loading className="py-4" />
            ) : !engine ? (
              <p className="text-small text-muted">
                The <Mono>{module.engine}</Mono> engine isn&apos;t registered on this backend.
              </p>
            ) : (
              <EngineConfigFields engineId={module.engine} engine={engine} spec={spec} onChange={setSpec} ocrOpts={ocrOpts} compact />
            )}
            <p className="mt-4 border-t border-line pt-3 text-xs text-muted">Applies to Run and Run on selected.</p>
          </div>
        </Panel>
      </div>

      <div className="mb-6">
        <OutputsPanel module={module} />
      </div>

      <Panel className="overflow-hidden">
        <PanelHeader title="Recent jobs" />
        {!s?.recent_jobs?.length ? (
          <EmptyState title="No jobs yet" />
        ) : (
          <JobsTable jobs={s.recent_jobs} engines={engines.data} documents={docs.data?.items} onChanged={() => summary.reload()} compact />
        )}
      </Panel>
    </Page>
  );
}
