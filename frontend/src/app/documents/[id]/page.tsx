"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Download, Loader2, Play, ScanText, SlidersHorizontal } from "lucide-react";
import { api, ApiError, downloadFile, errorMessage, isActive, type Block, type EngineInfo, type Entity } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { engineShortLabel } from "@/lib/engines";
import { formatBytes, formatDate, plural } from "@/lib/utils";
import { Count } from "@/components/ui/chip";
import { Button, Segmented, SegmentedButton } from "@/components/ui/button";
import { EmptyState, ErrorBanner, Loading, Mono, Spinner } from "@/components/ui/misc";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DocIcon, isMediaKind } from "@/components/doc-icon";
import { JobsTable } from "@/components/jobs-table";
import { RunEngineDialog } from "@/components/run-engine-dialog";
import { needsDialog } from "@/components/engine-forms";
import { PageViewer, type Overlay } from "@/components/workspace/page-viewer";
import { ArtifactDownload, ArtifactsPanel, ClassificationPanel, PiiPanel, TablesPanel, TextPanel, VisionPanel, visionOf } from "@/components/workspace/panels";
import { FrameStrip, MediaViewer, TranscriptPanel, findTranscriptJson, formatTimecode, useTranscript } from "@/components/workspace/media-viewer";

const precisionOf = (b: Block) => (typeof b.metadata?.bbox_precision === "string" ? b.metadata.bbox_precision : undefined);

type Tab = "text" | "tables" | "pii" | "vision" | "classification" | "transcript" | "artifacts" | "jobs";
const TABS: Tab[] = ["text", "tables", "pii", "vision", "classification", "transcript", "artifacts", "jobs"];

export default function DocumentWorkspacePage() {
  return (
    <Suspense fallback={<Loading />}>
      <Workspace />
    </Suspense>
  );
}

function Workspace() {
  const { id } = useParams<{ id: string }>();
  const search = useSearchParams();
  const initialTab = search.get("tab");

  const doc = useApi(() => api.getDocument(id), [id]);
  const model = useApi(() => api.getDocumentModel(id), [id]);
  const artifacts = useApi(() => api.documentArtifacts(id), [id]);
  const engines = useApi(() => api.listEngines(), []);
  const jobs = useApi(
    () => api.listJobs({ document_id: id, limit: 100 }),
    [id],
    (d) => (d?.items.some((j) => isActive(j.status)) ? 2000 : 0),
  );

  const media = isMediaKind(doc.data?.kind);
  const [tabState, setTab] = useState<Tab | null>(TABS.includes(initialTab as Tab) ? (initialTab as Tab) : null);
  const tab: Tab = tabState ?? (media ? "transcript" : "text");
  const [pageNumber, setPageNumber] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [dialog, setDialog] = useState<{ engine: EngineInfo | null } | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [review, setReview] = useState<{ key: string; ids: Set<string> } | null>(null);
  const [time, setTime] = useState(0);
  const seekRef = useRef<((t: number) => void) | null>(null);

  // When an active job finishes, refresh the model, artifacts and document metadata.
  const activeRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (!jobs.data) return;
    const nowActive = new Set(jobs.data.items.filter((j) => isActive(j.status)).map((j) => j.id));
    const finished = [...activeRef.current].some((jid) => !nowActive.has(jid));
    activeRef.current = nowActive;
    if (finished) {
      model.reload();
      artifacts.reload();
      doc.reload();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload fns are stable
  }, [jobs.data]);

  const m = model.data ?? null;
  const pageCount = m?.pages.length || doc.data?.page_count || 1;
  const page = m?.pages.find((p) => p.page_number === pageNumber);
  const hasVision = !!m?.pages.some((p) => visionOf(p));
  const translatedLangs = Object.keys((m?.metadata?.translations as Record<string, unknown> | undefined) ?? {});
  const office = doc.data?.kind === "office";
  const convertEngine = engines.data?.find((e) => e.engine_id === "convert");
  const convertedPdf = artifacts.data?.find((a) => a.engine_id === "convert" && a.format === "pdf");

  const transcriptArtifact = useMemo(() => findTranscriptJson(artifacts.data), [artifacts.data]);
  const transcript = useTranscript(media ? transcriptArtifact : undefined);

  const entityKey = useMemo(() => (m?.entities ?? []).map((e) => e.entity_id).join(","), [m]);
  const approved = useMemo(
    () => (review && review.key === entityKey ? review.ids : new Set((m?.entities ?? []).map((e) => e.entity_id))),
    [review, entityKey, m],
  );

  const overlays: Overlay[] = useMemo(() => {
    if (!m || media) return [];
    if (tab === "pii") {
      return m.entities
        .filter((e) => e.page_number === pageNumber)
        .map((e) => ({ id: e.entity_id, kind: "entity" as const, boxes: e.boxes?.length ? e.boxes : [e.bbox], label: `${e.type}: ${e.text}`, precision: e.precision }));
    }
    if (tab === "vision") {
      return (visionOf(page)?.objects ?? []).map((o) => ({ id: o.id, kind: "vision" as const, boxes: [o.bbox], label: o.label }));
    }
    const blocks = page?.blocks ?? [];
    if (tab === "tables") {
      return blocks.filter((b) => b.type === "table").map((b) => ({ id: b.block_id, kind: "table" as const, boxes: [b.bbox], label: "table", precision: precisionOf(b) }));
    }
    return blocks.map((b) => ({ id: b.block_id, kind: b.type === "table" ? ("table" as const) : ("block" as const), boxes: [b.bbox], label: b.type, precision: precisionOf(b) }));
  }, [m, media, tab, page, pageNumber]);

  const changePage = (p: number) => {
    setPageNumber(Math.min(Math.max(1, p), pageCount));
    setSelectedId(null);
  };

  const seek = (t: number) => {
    setTime(t);
    seekRef.current?.(t);
  };

  const selectEntity = (e: Entity) => {
    setSelectedId(e.entity_id);
    if (media) {
      // Media entities live on transcript blocks: seek to the segment start.
      const block = m?.pages.flatMap((p) => p.blocks).find((b) => b.block_id === e.block_id);
      const start = Number((block?.metadata as { start?: number } | undefined)?.start ?? block?.bbox?.[0] ?? NaN);
      if (Number.isFinite(start)) seek(start);
      return;
    }
    setPageNumber(e.page_number);
  };

  const entityTime = (e: Entity) => {
    const block = m?.pages.flatMap((p) => p.blocks).find((b) => b.block_id === e.block_id);
    const start = Number((block?.metadata as { start?: number } | undefined)?.start ?? NaN);
    return Number.isFinite(start) ? `At ${formatTimecode(start)}` : `Segment ${e.block_id}`;
  };

  const applicable = (engines.data ?? []).filter((e) => !doc.data || e.input_types.includes("*") || e.input_types.includes(doc.data.kind));
  // Redaction needs reviewed entities, so it runs from the PII tab rather than the toolbar.
  const toolbar = applicable.filter((e) => e.engine_id !== "redact");

  const quickRun = async (engine: EngineInfo) => {
    if (needsDialog(engine)) return setDialog({ engine });
    setRunError(null);
    try {
      await api.process(engine.engine_id, { document_id: id, provider: null, config: {} });
      jobs.reload();
    } catch (e) {
      setRunError(`${engine.name}: ${errorMessage(e)}`);
    }
  };

  const activeJobs = jobs.data?.items.filter((j) => isActive(j.status)) ?? [];
  const runningEngines = new Set(activeJobs.map((j) => j.engine_id));
  const ocrEngine = engines.data?.find((e) => e.engine_id === (media ? "media" : "ocr"));

  if (doc.error) {
    const notFound = doc.error instanceof ApiError && doc.error.status === 404;
    return (
      <div className="p-8">
        <Link href="/documents" className="mb-4 inline-flex items-center gap-1 text-small text-muted hover:text-ink">
          <ArrowLeft className="h-4 w-4" /> Documents
        </Link>
        {notFound ? <EmptyState title="Document not found" description="It may have been deleted or belong to another workspace." /> : <ErrorBanner error={doc.error} />}
      </div>
    );
  }

  const needsModel = tab === "text" || tab === "tables" || tab === "pii" || tab === "vision" || tab === "classification";
  const mediaMeta = (doc.data?.metadata as { media?: { duration_s?: number } } | undefined)?.media;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Header + engine toolbar */}
      <div className="border-b border-line bg-ground px-5 py-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <Link href="/documents" className="rounded-sm p-1 text-faint hover:bg-fill hover:text-ink" title="Back to documents" aria-label="Back to documents">
            <ArrowLeft className="h-4 w-4" />
          </Link>
          {doc.data ? (
            <div className="flex min-w-0 items-center gap-2.5">
              <DocIcon kind={doc.data.kind} />
              <div className="min-w-0">
                <h1 className="truncate text-[17px] leading-tight font-medium tracking-[-0.01em] text-ink">{doc.data.filename}</h1>
                <div className="flex flex-wrap items-center gap-x-2 text-xs text-muted">
                  <span>{doc.data.kind}</span>
                  {doc.data.doc_type && <span>· {doc.data.doc_type.replace(/_/g, " ")}</span>}
                  <span>
                    · <Mono className="text-xs">{formatBytes(doc.data.size_bytes)}</Mono>
                  </span>
                  {!media && doc.data.page_count != null && <span>· {plural(doc.data.page_count, "page")}</span>}
                  {media && mediaMeta?.duration_s != null && (
                    <span>
                      · <Mono className="text-xs">{formatTimecode(mediaMeta.duration_s)}</Mono>
                    </span>
                  )}
                  <span>· {formatDate(doc.data.created_at)}</span>
                </div>
              </div>
            </div>
          ) : (
            <Spinner />
          )}
          <div className="ml-auto flex items-center gap-2">
            {toolbar.length > 0 && (
              <Segmented aria-label="Run an engine">
                {toolbar.map((e) => (
                  <SegmentedButton
                    key={e.engine_id}
                    onClick={() => quickRun(e)}
                    title={needsDialog(e) ? `Run ${e.name} with options` : `Run ${e.name} with default settings`}
                    className={runningEngines.has(e.engine_id) ? "text-signal" : undefined}
                  >
                    {runningEngines.has(e.engine_id) ? <Loader2 className="animate-spin" /> : <Play />}
                    {engineShortLabel(e)}
                  </SegmentedButton>
                ))}
                <SegmentedButton onClick={() => setDialog({ engine: null })} title="Run with options" aria-label="Run with options">
                  <SlidersHorizontal />
                </SegmentedButton>
              </Segmented>
            )}
            {doc.data && (
              <Button
                size="icon"
                variant="ghost"
                title="Download original"
                aria-label="Download original"
                onClick={() => downloadFile(api.contentUrl(id), doc.data!.filename).catch((e) => setRunError(errorMessage(e)))}
              >
                <Download />
              </Button>
            )}
          </div>
        </div>
        {(runError || engines.error) && <ErrorBanner error={runError ?? engines.error} className="mt-2" />}
        {activeJobs.length > 0 && (
          <div className="mt-2 flex items-center gap-2 text-small text-signal">
            <span className="h-1.5 w-1.5 animate-signal-pulse rounded-full bg-signal" />
            {activeJobs.length === 1 ? "1 job" : `${activeJobs.length} jobs`} in progress: {activeJobs.map((j) => `${j.engine_id} (${j.status})`).join(", ")}
          </div>
        )}
      </div>

      {/* Split workspace */}
      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-1 flex-col">
          {!doc.data ? (
            <Loading className="flex-1 bg-viewer" />
          ) : office ? (
            <div className="flex flex-1 items-center justify-center bg-viewer p-8">
              <div className="w-full max-w-md rounded-md bg-surface p-6 shadow-page">
                <div className="text-section text-ink">No page preview for office documents</div>
                <p className="mt-1 text-small text-muted">Convert this file to PDF, then run OCR and the other engines on the PDF output.</p>
                <div className="mt-4 flex gap-2">
                  {convertEngine && (
                    <Button variant="primary" onClick={() => setDialog({ engine: convertEngine })} disabled={runningEngines.has("convert")}>
                      {runningEngines.has("convert") ? <Loader2 className="animate-spin" /> : <Play />}
                      {runningEngines.has("convert") ? "Converting" : "Convert to PDF"}
                    </Button>
                  )}
                  {convertedPdf && <ArtifactDownload artifact={convertedPdf} label="Download PDF" onError={setRunError} />}
                </div>
              </div>
            </div>
          ) : media ? (
            <>
              <div className="min-h-0 flex-1">
                <MediaViewer doc={doc.data} onTime={setTime} seekRef={seekRef} />
              </div>
              {doc.data.kind === "video" && <FrameStrip artifacts={artifacts.data} time={time} onSeek={seek} />}
            </>
          ) : (
            <PageViewer
              documentId={id}
              pageNumber={pageNumber}
              pageCount={pageCount}
              page={page}
              overlays={overlays}
              selectedId={selectedId}
              onSelect={setSelectedId}
              onPageChange={changePage}
            />
          )}
        </div>

        <div className="flex w-[380px] shrink-0 flex-col border-l border-line bg-surface xl:w-[460px]">
          <Tabs
            value={tab}
            onValueChange={(v) => {
              setTab(v as Tab);
              setSelectedId(null);
            }}
            className="flex min-h-0 flex-1 flex-col"
          >
            <TabsList className="overflow-x-auto">
              {media ? (
                <TabsTrigger value="transcript">
                  Transcript{transcript.segments?.length ? <Count>{transcript.segments.length}</Count> : null}
                </TabsTrigger>
              ) : (
                <>
                  <TabsTrigger value="text">Text</TabsTrigger>
                  <TabsTrigger value="tables">Tables</TabsTrigger>
                </>
              )}
              <TabsTrigger value="pii">PII{m?.entities.length ? <Count>{m.entities.length}</Count> : null}</TabsTrigger>
              {!media && hasVision && <TabsTrigger value="vision">Vision</TabsTrigger>}
              {!media && <TabsTrigger value="classification">Class</TabsTrigger>}
              <TabsTrigger value="artifacts">Artifacts{artifacts.data?.length ? <Count>{artifacts.data.length}</Count> : null}</TabsTrigger>
              <TabsTrigger value="jobs">Jobs{activeJobs.length ? <Count signal>{activeJobs.length}</Count> : null}</TabsTrigger>
            </TabsList>

            <div className="min-h-0 flex-1 overflow-y-auto">
              {needsModel &&
                (model.loading ? (
                  <Loading />
                ) : model.error ? (
                  <ErrorBanner error={model.error} className="m-3" />
                ) : !m ? (
                  <EmptyState
                    icon={<ScanText />}
                    title={media ? "Transcribe this file first" : "Run OCR and extraction first"}
                    description={
                      media
                        ? "PII detection on audio and video reads the transcript. Run the media engine to create one."
                        : "This document has no document model yet. Extract its text and layout to enable text, tables, PII and classification."
                    }
                    action={
                      ocrEngine && (
                        <Button variant="primary" onClick={() => setDialog({ engine: ocrEngine })} disabled={runningEngines.has(ocrEngine.engine_id)}>
                          {runningEngines.has(ocrEngine.engine_id) ? <Loader2 className="animate-spin" /> : <Play />}
                          {runningEngines.has(ocrEngine.engine_id) ? "Running" : media ? "Transcribe" : "Run OCR"}
                        </Button>
                      )
                    }
                  />
                ) : null)}

              {m && (
                <>
                  <TabsContent value="text">
                    <TextPanel page={page} selectedId={selectedId} onSelect={setSelectedId} languages={translatedLangs} />
                  </TabsContent>
                  <TabsContent value="tables">
                    <TablesPanel
                      model={m}
                      selectedId={selectedId}
                      onSelect={(p, b) => {
                        setPageNumber(p);
                        setSelectedId(b);
                      }}
                    />
                  </TabsContent>
                  <TabsContent value="pii" className="h-full">
                    <PiiPanel
                      model={m}
                      documentId={id}
                      selectedId={selectedId}
                      onSelect={selectEntity}
                      approved={approved}
                      setApproved={(ids) => setReview({ key: entityKey, ids })}
                      onRedactStarted={() => jobs.reload()}
                      locate={media ? entityTime : undefined}
                    />
                  </TabsContent>
                  <TabsContent value="vision">
                    <VisionPanel
                      model={m}
                      pageNumber={pageNumber}
                      selectedId={selectedId}
                      onSelect={(p, oid) => {
                        setPageNumber(p);
                        setSelectedId(oid);
                      }}
                    />
                  </TabsContent>
                  <TabsContent value="classification">
                    <ClassificationPanel model={m} />
                  </TabsContent>
                </>
              )}
              <TabsContent value="transcript">
                {!transcriptArtifact && !artifacts.loading ? (
                  <EmptyState
                    title="No transcript yet"
                    description="Run the media engine with the transcribe task to get timed segments."
                    action={
                      ocrEngine && (
                        <Button variant="primary" onClick={() => setDialog({ engine: ocrEngine })}>
                          <Play /> Transcribe
                        </Button>
                      )
                    }
                  />
                ) : (
                  <TranscriptPanel segments={transcript.segments} loading={transcript.loading || artifacts.loading} error={transcript.error} time={time} onSeek={seek} />
                )}
              </TabsContent>
              <TabsContent value="artifacts">
                <ArtifactsPanel artifacts={artifacts.data} error={artifacts.error} />
              </TabsContent>
              <TabsContent value="jobs">
                {jobs.error ? (
                  <ErrorBanner error={jobs.error} className="m-3" />
                ) : !jobs.data?.items.length ? (
                  <EmptyState title="No jobs for this document" description="Run an engine from the toolbar." />
                ) : (
                  <JobsTable jobs={jobs.data.items} engines={engines.data} showDocument={false} compact onChanged={() => jobs.reload()} />
                )}
              </TabsContent>
            </div>
          </Tabs>
        </div>
      </div>

      <RunEngineDialog
        engine={dialog?.engine ?? null}
        engines={dialog && !dialog.engine ? applicable : undefined}
        documentId={id}
        docKind={doc.data?.kind}
        open={dialog !== null}
        onOpenChange={(o) => !o && setDialog(null)}
        onStarted={() => jobs.reload()}
      />
    </div>
  );
}
