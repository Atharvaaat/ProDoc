"use client";

import { useEffect, useRef, useState } from "react";
import { FileAudio } from "lucide-react";
import { api, type Artifact, type Document } from "@/lib/api";
import { useBlobUrl } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { EmptyState, Spinner } from "@/components/ui/misc";

export interface Segment {
  start: number;
  end: number;
  text: string;
  speaker?: string | null;
}

export function formatTimecode(sec: number): string {
  if (!Number.isFinite(sec)) return "—";
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = Math.floor(sec % 60);
  const mm = String(m).padStart(2, "0");
  const ss = String(s).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

function parseSegments(v: unknown): Segment[] {
  const arr = Array.isArray(v) ? v : v && typeof v === "object" ? ((v as Record<string, unknown>).segments as unknown[]) : null;
  if (!Array.isArray(arr)) return [];
  return arr
    .map((x) => {
      const o = (x ?? {}) as Record<string, unknown>;
      return {
        start: Number(o.start ?? o.start_time ?? 0),
        end: Number(o.end ?? o.end_time ?? 0),
        text: String(o.text ?? "").trim(),
        speaker: (o.speaker as string) ?? null,
      };
    })
    .filter((s) => s.text);
}

/** Transcript artifact (media/transcript.json) of a document, if any. */
export function findTranscriptJson(artifacts: Artifact[] | undefined): Artifact | undefined {
  return [...(artifacts ?? [])]
    .filter((a) => /(^|\/)media\/transcript\.json$/.test(a.path) || (a.engine_id === "media" && a.format === "json" && /transcript/.test(a.path)))
    .sort((a, b) => b.version - a.version)[0];
}

export function useTranscript(artifact: Artifact | undefined) {
  const [state, setState] = useState<{ id: string | null; segments: Segment[] | null; error: string | null }>({ id: null, segments: null, error: null });
  useEffect(() => {
    if (!artifact) return;
    let cancelled = false;
    api
      .blob(api.artifactDownloadUrl(artifact))
      .then((b) => b.text())
      .then((t) => !cancelled && setState({ id: artifact.id, segments: parseSegments(JSON.parse(t)), error: null }))
      .catch((e) => !cancelled && setState({ id: artifact.id, segments: [], error: String(e?.message ?? e) }));
    return () => {
      cancelled = true;
    };
  }, [artifact]);
  if (!artifact) return { segments: null, error: null, loading: false };
  const fresh = state.id === artifact.id;
  return { segments: fresh ? state.segments : null, error: fresh ? state.error : null, loading: !fresh };
}

/** Audio / video player for the original file (fetched with the workspace header as a blob). */
export function MediaViewer({
  doc,
  onTime,
  seekRef,
}: {
  doc: Document;
  onTime?: (t: number) => void;
  seekRef?: React.MutableRefObject<((t: number) => void) | null>;
}) {
  const { src, error } = useBlobUrl(api.contentUrl(doc.id));
  const ref = useRef<HTMLMediaElement | null>(null);
  useEffect(() => {
    if (!seekRef) return;
    seekRef.current = (t: number) => {
      if (!ref.current) return;
      ref.current.currentTime = t;
      void ref.current.play().catch(() => undefined);
    };
  }, [seekRef]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-11 items-center border-b border-line bg-surface px-4 text-small text-muted">
        {doc.kind === "video" ? "Video" : "Audio"} · <span className="ml-1 font-mono text-code">{doc.content_type}</span>
      </div>
      <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto bg-viewer p-8">
        {error ? (
          <EmptyState icon={<FileAudio />} title="Couldn't load the media file" description={error.message} />
        ) : !src ? (
          <Spinner className="h-5 w-5" />
        ) : doc.kind === "video" ? (
          <video
            ref={(el) => {
              ref.current = el;
            }}
            src={src}
            controls
            className="max-h-full w-full max-w-4xl bg-black shadow-page"
            onTimeUpdate={(e) => onTime?.(e.currentTarget.currentTime)}
          />
        ) : (
          <div className="w-full max-w-xl rounded-md bg-surface p-6 shadow-page">
            <div className="mb-4 truncate text-sm font-medium text-ink">{doc.filename}</div>
            <audio
              ref={(el) => {
                ref.current = el;
              }}
              src={src}
              controls
              className="w-full"
              onTimeUpdate={(e) => onTime?.(e.currentTarget.currentTime)}
            />
          </div>
        )}
      </div>
    </div>
  );
}

export function TranscriptPanel({
  segments,
  loading,
  error,
  time,
  onSeek,
}: {
  segments: Segment[] | null;
  loading: boolean;
  error: string | null;
  time: number;
  onSeek: (t: number) => void;
}) {
  if (loading) return <div className="flex justify-center py-12"><Spinner /></div>;
  if (error) return <p className="p-4 text-small text-danger">Couldn&apos;t read the transcript: {error}</p>;
  if (!segments?.length)
    return <EmptyState title="No transcript yet" description="Run the media engine with the transcribe task to get timed segments." />;
  return (
    <ul className="divide-y divide-line">
      {segments.map((s, i) => {
        const current = time >= s.start && time < s.end;
        return (
          <li key={i}>
            <button
              onClick={() => onSeek(s.start)}
              className={cn("grid w-full grid-cols-[3.5rem_minmax(0,1fr)] gap-3 px-4 py-2 text-left hover:bg-fill", current && "bg-fill shadow-[inset_2px_0_0_var(--color-signal)]")}
            >
              <span className={cn("font-mono text-code tabular-nums", current ? "text-signal" : "text-faint")}>{formatTimecode(s.start)}</span>
              <span className="text-sm text-ink">
                {s.speaker && <span className="mr-1.5 text-muted">{s.speaker}</span>}
                {s.text}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function FrameThumb({ artifact, onClick, active }: { artifact: Artifact; onClick: () => void; active: boolean }) {
  const { src } = useBlobUrl(api.artifactDownloadUrl(artifact));
  const ts = Number((artifact.metadata as { timestamp_s?: number })?.timestamp_s ?? NaN);
  return (
    <button onClick={onClick} className={cn("shrink-0 text-left", active && "outline-2 outline-signal")} title={`Frame at ${formatTimecode(ts)}`}>
      <span className="block h-16 w-28 overflow-hidden rounded-sm border border-line bg-fill">
        {/* eslint-disable-next-line @next/next/no-img-element -- blob: URL from authenticated fetch */}
        {src && <img src={src} alt="" className="h-full w-full object-cover" />}
      </span>
      <span className="mt-0.5 block font-mono text-xs text-muted tabular-nums">{formatTimecode(ts)}</span>
    </button>
  );
}

/** Horizontal strip of extracted video frames (media/frames/frame-NNNN.png); click seeks. */
export function FrameStrip({ artifacts, time, onSeek }: { artifacts: Artifact[] | undefined; time: number; onSeek: (t: number) => void }) {
  const frames = (artifacts ?? [])
    .filter((a) => a.artifact_type === "video_frame" || /(^|\/)media\/frames\/frame-\d+\.png$/.test(a.path))
    .sort((a, b) => a.path.localeCompare(b.path))
    .slice(0, 60);
  if (!frames.length) return null;
  const tsOf = (a: Artifact) => Number((a.metadata as { timestamp_s?: number })?.timestamp_s ?? 0);
  let current = -1;
  frames.forEach((f, i) => {
    if (tsOf(f) <= time) current = i;
  });
  return (
    <div className="border-t border-line bg-surface px-4 py-3">
      <div className="mb-2 text-small text-muted">
        Frames <span className="font-mono text-xs text-faint">{frames.length}</span>
      </div>
      <div className="flex gap-2 overflow-x-auto pb-1">
        {frames.map((f, i) => (
          <FrameThumb key={f.id} artifact={f} active={i === current} onClick={() => onSeek(tsOf(f))} />
        ))}
      </div>
    </div>
  );
}
