"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Download, ShieldCheck, Table2, Tag, Package } from "lucide-react";
import { api, downloadFile, errorMessage, type Artifact, type Block, type DocumentModel, type Entity, type Page } from "@/lib/api";
import { cn, formatBytes, formatDate, humanize, pct } from "@/lib/utils";
import { Chip, Count } from "@/components/ui/chip";
import { Bars } from "@/components/ui/panel";
import { Button, Segmented, SegmentedButton } from "@/components/ui/button";
import { EmptyState, ErrorBanner } from "@/components/ui/misc";

function useScrollToSelected(selectedId: string | null, attr: string) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!selectedId) return;
    const el = ref.current?.querySelector<HTMLElement>(`[${attr}="${CSS.escape(selectedId)}"]`);
    el?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [selectedId, attr]);
  return ref;
}

// ---------------------------------------------------------------------------------------------
// Text
// ---------------------------------------------------------------------------------------------

export function TextPanel({
  page,
  selectedId,
  onSelect,
  languages = [],
}: {
  page: Page | undefined;
  selectedId: string | null;
  onSelect: (blockId: string) => void;
  /** Translated languages available in the model (model.metadata.translations keys). */
  languages?: string[];
}) {
  const ref = useScrollToSelected(selectedId, "data-block-id");
  const [langState, setLang] = useState<string>("");
  const lang = languages.includes(langState) ? langState : "";
  if (!page) return <EmptyState title="No page data" />;
  if (!page.blocks.length)
    return (
      <EmptyState
        title="No text on this page"
        description={page.needs_ocr ? "This page looks scanned — run OCR with an OCR-capable provider." : undefined}
      />
    );
  return (
    <div ref={ref}>
      {languages.length > 0 && (
        <div className="flex items-center gap-2 border-b border-line px-4 py-2">
          <span className="text-small text-muted">Show</span>
          <Segmented>
            <SegmentedButton active={!lang} onClick={() => setLang("")}>
              Original
            </SegmentedButton>
            {languages.map((l) => (
              <SegmentedButton key={l} active={lang === l} onClick={() => setLang(l)} className="font-mono">
                {l}
              </SegmentedButton>
            ))}
          </Segmented>
        </div>
      )}
      <div className="divide-y divide-line">
        {page.blocks.map((b) => (
          <BlockCard key={b.block_id} block={b} lang={lang} selected={b.block_id === selectedId} onClick={() => onSelect(b.block_id)} />
        ))}
      </div>
    </div>
  );
}

function BlockCard({ block, selected, onClick, lang }: { block: Block; selected: boolean; onClick: () => void; lang?: string }) {
  const tr = lang ? (block.metadata?.translations as Record<string, string> | undefined)?.[lang] : undefined;
  const trRows = lang ? (block.metadata?.translated_rows as Record<string, (string | null)[][]> | undefined)?.[lang] : undefined;
  const rows = lang ? trRows ?? block.rows : block.rows;
  const text = lang ? tr : block.text;
  return (
    <button
      data-block-id={block.block_id}
      onClick={onClick}
      className={cn(
        "block w-full px-4 py-2.5 text-left transition-colors hover:bg-fill",
        selected && "bg-fill shadow-[inset_2px_0_0_var(--color-signal)]",
      )}
    >
      <div className="mb-1 flex items-center gap-2 text-xs text-faint">
        <span className="text-muted">{block.type}</span>
        {block.confidence != null && <span className="font-mono tabular-nums">{pct(block.confidence)}</span>}
        {typeof block.metadata?.bbox_precision === "string" && block.metadata.bbox_precision !== "word" && (
          <span title="Location precision of this block's box">~{block.metadata.bbox_precision}</span>
        )}
        <span className="ml-auto font-mono">{block.block_id}</span>
      </div>
      {block.type === "table" && rows ? (
        <MiniTable rows={rows} max={4} />
      ) : (
        <p className={cn("text-sm whitespace-pre-wrap text-ink", block.type === "heading" && "font-semibold")}>
          {text || <span className="text-faint">{lang ? "Not translated" : "Empty"}</span>}
        </p>
      )}
    </button>
  );
}

function MiniTable({ rows, max }: { rows: (string | null)[][]; max?: number }) {
  const shown = max ? rows.slice(0, max) : rows;
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-small">
        <tbody>
          {shown.map((r, i) => (
            <tr key={i} className={i === 0 ? "bg-fill font-medium" : undefined}>
              {r.map((c, j) => (
                <td key={j} className="border border-line px-1.5 py-1 align-top text-ink">
                  {c ?? ""}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {max && rows.length > max && <div className="mt-1 text-xs text-faint">{rows.length - max} more rows</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Tables
// ---------------------------------------------------------------------------------------------

export function TablesPanel({
  model,
  selectedId,
  onSelect,
}: {
  model: DocumentModel;
  selectedId: string | null;
  onSelect: (page: number, blockId: string) => void;
}) {
  const ref = useScrollToSelected(selectedId, "data-block-id");
  const tables = model.pages.flatMap((p) => p.blocks.filter((b) => b.type === "table").map((b) => ({ page: p.page_number, block: b })));
  if (!tables.length) return <EmptyState icon={<Table2 />} title="No tables detected" />;
  return (
    <div ref={ref} className="divide-y divide-line">
      {tables.map(({ page, block }, i) => (
        <button
          key={block.block_id}
          data-block-id={block.block_id}
          onClick={() => onSelect(page, block.block_id)}
          className={cn(
            "block w-full px-4 py-3 text-left hover:bg-fill",
            selectedId === block.block_id && "bg-fill shadow-[inset_2px_0_0_var(--color-signal)]",
          )}
        >
          <div className="mb-2 flex items-center gap-2 text-small text-muted">
            <span className="font-medium text-ink">Table {i + 1}</span>
            <span>page {page}</span>
            {block.rows && (
              <span className="font-mono text-xs">
                {block.rows.length}×{block.rows[0]?.length ?? 0}
              </span>
            )}
          </div>
          {block.rows ? <MiniTable rows={block.rows} /> : <p className="text-sm whitespace-pre-wrap">{block.text}</p>}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// PII
// ---------------------------------------------------------------------------------------------

export function PiiPanel({
  model,
  documentId,
  selectedId,
  onSelect,
  approved,
  setApproved,
  onRedactStarted,
  locate,
}: {
  /** Location label for an entity row (defaults to "Page N"). */
  locate?: (e: Entity) => string;
  model: DocumentModel;
  documentId: string;
  selectedId: string | null;
  onSelect: (e: Entity) => void;
  approved: Set<string>;
  setApproved: (s: Set<string>) => void;
  onRedactStarted: () => void;
}) {
  const ref = useScrollToSelected(selectedId, "data-entity-id");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const groups = useMemo(() => {
    const m = new Map<string, Entity[]>();
    for (const e of model.entities) {
      if (!m.has(e.type)) m.set(e.type, []);
      m.get(e.type)!.push(e);
    }
    return [...m.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [model.entities]);

  if (!model.entities.length)
    return (
      <EmptyState
        icon={<ShieldCheck />}
        title="No entities detected"
        description="Run the PII engine on this document to detect personal data for review."
      />
    );

  const toggle = (id: string) => {
    const n = new Set(approved);
    if (n.has(id)) n.delete(id);
    else n.add(id);
    setApproved(n);
  };
  const setGroup = (ents: Entity[], on: boolean) => {
    const n = new Set(approved);
    ents.forEach((e) => (on ? n.add(e.entity_id) : n.delete(e.entity_id)));
    setApproved(n);
  };

  const redact = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.process("redact", { document_id: documentId, config: { entity_ids: [...approved] } });
      setNotice(`Redaction job started for ${approved.size} entit${approved.size === 1 ? "y" : "ies"}. The redacted file will appear under Artifacts.`);
      onRedactStarted();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center gap-2 border-b border-line px-4 py-2">
        <span className="text-small text-muted">
          <span className="font-mono text-ink tabular-nums">{approved.size}</span> of {model.entities.length} marked for redaction
        </span>
        <div className="ml-auto flex gap-1">
          <Button size="sm" variant="ghost" onClick={() => setApproved(new Set(model.entities.map((e) => e.entity_id)))}>
            All
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setApproved(new Set())}>
            None
          </Button>
          <Button size="sm" variant="danger" disabled={busy || approved.size === 0} onClick={redact}>
            <ShieldCheck /> {busy ? "Starting" : "Redact"}
          </Button>
        </div>
      </div>
      {(error || notice) && (
        <div className="space-y-2 px-4 pt-3">
          <ErrorBanner error={error} />
          {notice && <div className="rounded-md border border-line px-3 py-2 text-small text-ink">{notice}</div>}
        </div>
      )}
      <div ref={ref} className="min-h-0 flex-1 overflow-y-auto pb-4">
        {groups.map(([type, ents]) => {
          const allOn = ents.every((e) => approved.has(e.entity_id));
          return (
            <div key={type}>
              <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-line bg-fill px-4 py-1.5">
                <input
                  type="checkbox"
                  checked={allOn}
                  ref={(el) => {
                    if (el) el.indeterminate = !allOn && ents.some((e) => approved.has(e.entity_id));
                  }}
                  onChange={() => setGroup(ents, !allOn)}
                  className="h-3.5 w-3.5"
                />
                <span className="text-small font-medium text-ink">{humanize(type)}</span>
                <Count>{ents.length}</Count>
              </div>
              <ul className="divide-y divide-line">
                {ents.map((e) => (
                  <li
                    key={e.entity_id}
                    data-entity-id={e.entity_id}
                    className={cn(
                      "flex items-center gap-2.5 px-4 py-1.5 hover:bg-fill",
                      selectedId === e.entity_id && "bg-fill shadow-[inset_2px_0_0_var(--color-signal)]",
                    )}
                  >
                    <input
                      type="checkbox"
                      checked={approved.has(e.entity_id)}
                      onChange={() => toggle(e.entity_id)}
                      className="h-3.5 w-3.5"
                      aria-label={`Redact ${e.text}`}
                    />
                    <button onClick={() => onSelect(e)} className="min-w-0 flex-1 text-left">
                      <span className="block truncate text-sm text-ink">{e.text}</span>
                      <span className="text-xs text-faint">
                        {locate ? locate(e) : `Page ${e.page_number}`} · {pct(e.confidence)}
                        {e.source ? ` · ${e.source}` : ""}
                        {e.precision && e.precision !== "word" ? ` · ~${e.precision}` : ""}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Classification
// ---------------------------------------------------------------------------------------------

export function ClassificationPanel({ model }: { model: DocumentModel }) {
  const c = model.classification;
  if (!c)
    return <EmptyState icon={<Tag />} title="Not classified yet" description="Run the classification engine on this document." />;
  const scores = Object.entries(c.scores ?? {}).sort((a, b) => b[1] - a[1]);
  return (
    <div className="space-y-5 p-4">
      <div>
        <div className="text-small text-muted">Document type</div>
        <div className="mt-1 flex items-baseline gap-3">
          <span className="text-[22px] font-medium tracking-[-0.01em] text-ink">{humanize(c.label)}</span>
          <span className="font-mono text-code text-signal tabular-nums">{pct(c.confidence)}</span>
        </div>
      </div>
      {scores.length > 0 && (
        <div>
          <div className="mb-2 text-small font-medium text-ink">Scores</div>
          <Bars rows={scores.map(([label, v]) => ({ key: label, label: humanize(label), value: v }))} highlight={c.label} format={(v) => v.toFixed(2)} labelWidth="8rem" />
        </div>
      )}
      {c.evidence?.length > 0 && (
        <div>
          <div className="mb-2 text-small font-medium text-ink">Evidence</div>
          <div className="flex flex-wrap gap-1.5">
            {c.evidence.map((e, i) => (
              <Chip key={i}>{e}</Chip>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Artifacts
// ---------------------------------------------------------------------------------------------

export function ArtifactsPanel({ artifacts, error }: { artifacts: Artifact[] | undefined; error?: Error }) {
  const [dlError, setDlError] = useState<string | null>(null);
  if (error) return <ErrorBanner error={error} className="m-3" />;
  if (!artifacts?.length)
    return <EmptyState icon={<Package />} title="No artifacts yet" description="Engine outputs such as the document model, markdown, reports and redacted files appear here." />;
  const sorted = [...artifacts].sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  return (
    <div>
      <ErrorBanner error={dlError} className="m-3" />
      <ul className="divide-y divide-line">
        {sorted.map((a) => (
          <li key={a.id} className="flex items-center gap-3 px-4 py-2.5">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="truncate text-sm font-medium text-ink">{humanize(a.artifact_type)}</span>
                <Chip mono>v{a.version}</Chip>
                <Chip mono>{a.format}</Chip>
              </div>
              <div className="mt-0.5 truncate font-mono text-xs text-faint" title={a.path}>
                {a.path}
              </div>
              <div className="text-xs text-muted">
                {a.engine_id ?? "—"}
                {a.engine_version ? ` ${a.engine_version}` : ""} · <span className="font-mono">{formatBytes(a.size_bytes)}</span> · {formatDate(a.created_at)}
              </div>
            </div>
            <ArtifactDownload artifact={a} onError={setDlError} />
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ArtifactDownload({ artifact, onError, label }: { artifact: Artifact; onError?: (m: string | null) => void; label?: string }) {
  const [busy, setBusy] = useState(false);
  const go = async () => {
    onError?.(null);
    setBusy(true);
    try {
      await downloadFile(api.artifactDownloadUrl(artifact), artifact.path.split("/").pop() || `${artifact.artifact_type}.${artifact.format}`);
    } catch (e) {
      onError?.(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return label ? (
    <Button size="sm" onClick={go} disabled={busy}>
      <Download /> {label}
    </Button>
  ) : (
    <Button size="icon-sm" onClick={go} disabled={busy} title="Download" aria-label={`Download ${artifact.path}`}>
      <Download />
    </Button>
  );
}

// ---------------------------------------------------------------------------------------------
// Vision (page.metadata.vision written by the vision engine)
// ---------------------------------------------------------------------------------------------

export interface VisionObject {
  id: string;
  label: string;
  confidence?: number | null;
  bbox: [number, number, number, number];
  page_number?: number;
  description?: string;
  title?: string;
  summary?: string;
}

export interface VisionPageMeta {
  task?: string;
  counts?: Record<string, number>;
  objects?: VisionObject[];
  caption?: string;
  tags?: string[];
  facts?: string[];
  images?: { index?: number; width?: number; height?: number; bbox?: number[]; path?: string }[];
}

export const visionOf = (p: Page | undefined): VisionPageMeta | null => {
  const v = (p?.metadata as { vision?: VisionPageMeta } | undefined)?.vision;
  return v && typeof v === "object" ? v : null;
};

export function VisionPanel({
  model,
  pageNumber,
  selectedId,
  onSelect,
}: {
  model: DocumentModel;
  pageNumber: number;
  selectedId: string | null;
  onSelect: (page: number, id: string) => void;
}) {
  const ref = useScrollToSelected(selectedId, "data-vision-id");
  const pages = model.pages.filter((p) => visionOf(p));
  if (!pages.length)
    return <EmptyState title="No vision results" description="Run the vision engine to detect objects, describe pages or extract images." />;
  const totals: Record<string, number> = {};
  pages.forEach((p) => Object.entries(visionOf(p)?.counts ?? {}).forEach(([k, n]) => (totals[k] = (totals[k] ?? 0) + n)));
  const current = model.pages.find((p) => p.page_number === pageNumber);
  const v = visionOf(current);
  return (
    <div ref={ref}>
      {Object.keys(totals).length > 0 && (
        <div className="border-b border-line px-4 py-3">
          <div className="mb-2 text-small font-medium text-ink">Counts, all pages</div>
          <Bars rows={Object.entries(totals).sort((a, b) => b[1] - a[1]).map(([k, n]) => ({ key: k, label: humanize(k), value: n }))} labelWidth="8rem" />
        </div>
      )}
      <div className="flex items-center justify-between border-b border-line bg-fill px-4 py-1.5 text-small">
        <span className="font-medium text-ink">Page {pageNumber}</span>
        <span className="text-muted">{v?.task ? humanize(v.task) : "Not processed"}</span>
      </div>
      {!v ? (
        <p className="px-4 py-6 text-small text-muted">The vision engine didn&apos;t process this page.</p>
      ) : (
        <>
          {v.caption && <p className="border-b border-line px-4 py-3 text-sm text-ink">{v.caption}</p>}
          {!!v.facts?.length && (
            <ul className="list-disc border-b border-line py-3 pr-4 pl-8 text-small text-ink">
              {v.facts.map((f, i) => (
                <li key={i}>{f}</li>
              ))}
            </ul>
          )}
          {!!v.tags?.length && (
            <div className="flex flex-wrap gap-1.5 border-b border-line px-4 py-3">
              {v.tags.map((t) => (
                <Chip key={t}>{t}</Chip>
              ))}
            </div>
          )}
          {!!v.images?.length && (
            <p className="border-b border-line px-4 py-3 text-small text-muted">
              {v.images.length} embedded image{v.images.length === 1 ? "" : "s"} exported. Download them from the Artifacts tab.
            </p>
          )}
          {!!v.objects?.length && (
            <ul className="divide-y divide-line">
              {v.objects.map((o) => (
                <li key={o.id} data-vision-id={o.id}>
                  <button
                    onClick={() => onSelect(pageNumber, o.id)}
                    className={cn("flex w-full items-start gap-3 px-4 py-2 text-left hover:bg-fill", selectedId === o.id && "bg-fill shadow-[inset_2px_0_0_var(--color-signal)]")}
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm text-ink">{o.title || humanize(o.label)}</span>
                      {(o.description || o.summary) && <span className="block text-small text-muted">{o.description || o.summary}</span>}
                    </span>
                    {o.confidence != null && <span className="font-mono text-code text-faint tabular-nums">{pct(o.confidence)}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
