"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut, ImageOff } from "lucide-react";
import { api, type BBox, type Page } from "@/lib/api";
import { useBlobUrl } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Spinner } from "@/components/ui/misc";

export interface Overlay {
  id: string;
  /** One or more boxes in page units (top-left origin). */
  boxes: BBox[];
  kind: "block" | "table" | "entity" | "vision";
  label?: string;
  /** bbox precision; "page"/"block" boxes are approximate and drawn dashed. */
  precision?: string;
}

const PREVIEW_ZOOM = 2;

/**
 * Page image + absolutely positioned overlay. Boxes are scaled by renderedImageWidth / page.width
 * (same factor vertically, since the preview preserves the page aspect ratio).
 */
export function PageViewer({
  documentId,
  pageNumber,
  pageCount,
  page,
  overlays,
  selectedId,
  onSelect,
  onPageChange,
}: {
  documentId: string;
  pageNumber: number;
  pageCount: number;
  page: Page | undefined;
  overlays: Overlay[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onPageChange: (p: number) => void;
}) {
  const [scalePct, setScalePct] = useState(100);
  const { src, error } = useBlobUrl(api.previewUrl(documentId, pageNumber, PREVIEW_ZOOM));
  const imgRef = useRef<HTMLImageElement>(null);
  const [rendered, setRendered] = useState<{ w: number; h: number } | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  // Track the rendered image size so overlay boxes stay aligned when the layout/zoom changes.
  useEffect(() => {
    const img = imgRef.current;
    if (!img) return;
    const ro = new ResizeObserver(() => setRendered({ w: img.clientWidth, h: img.clientHeight }));
    ro.observe(img);
    return () => ro.disconnect();
  }, [src]);

  // Scroll the selected overlay into view.
  useEffect(() => {
    if (!selectedId) return;
    const el = scrollRef.current?.querySelector<HTMLElement>(`[data-overlay-id="${CSS.escape(selectedId)}"]`);
    el?.scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" });
  }, [selectedId, pageNumber, rendered]);

  const scale = rendered && page ? rendered.w / page.width : 0;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-11 items-center justify-between gap-2 border-b border-line bg-surface px-3">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" disabled={pageNumber <= 1} onClick={() => onPageChange(pageNumber - 1)} title="Previous page" aria-label="Previous page">
            <ChevronLeft />
          </Button>
          <span className="flex items-center gap-1.5 px-1 text-small whitespace-nowrap text-muted">
            Page
            <input
              key={pageNumber}
              defaultValue={pageNumber}
              aria-label="Page number"
              onKeyDown={(e) => {
                if (e.key !== "Enter") return;
                const n = parseInt((e.target as HTMLInputElement).value, 10);
                if (n >= 1 && n <= pageCount) onPageChange(n);
              }}
              className="h-6 w-9 rounded-sm border border-line-strong text-center font-mono text-code text-ink focus:border-signal focus:outline-none"
            />
            <span className="font-mono text-code tabular-nums">of {pageCount || "?"}</span>
          </span>
          <Button variant="ghost" size="icon-sm" disabled={pageNumber >= pageCount} onClick={() => onPageChange(pageNumber + 1)} title="Next page" aria-label="Next page">
            <ChevronRight />
          </Button>
        </div>
        <div className="flex items-center gap-1.5">
          {page?.metadata?.ocr && (
            <Chip title={`OCR: ${[page.metadata.ocr.provider_type, page.metadata.ocr.integration_id].filter(Boolean).join(" · ")}`}>
              OCR {page.metadata.ocr.provider ?? page.metadata.ocr.provider_type ?? "unknown"}
              {page.metadata.ocr.model ? <span className="hidden text-faint xl:inline">{page.metadata.ocr.model}</span> : null}
            </Chip>
          )}
          {page && (
            <span className="mr-1 hidden font-mono text-xs whitespace-nowrap text-faint xl:inline">
              {Math.round(page.width)}×{Math.round(page.height)} {page.unit}
              {page.needs_ocr ? " · scanned" : ""}
            </span>
          )}
          <Button variant="ghost" size="icon-sm" onClick={() => setScalePct((s) => Math.max(40, s - 20))} title="Zoom out" aria-label="Zoom out">
            <ZoomOut />
          </Button>
          <button className="w-11 font-mono text-code text-muted tabular-nums hover:text-ink" onClick={() => setScalePct(100)} title="Fit width">
            {scalePct}%
          </button>
          <Button variant="ghost" size="icon-sm" onClick={() => setScalePct((s) => Math.min(300, s + 20))} title="Zoom in" aria-label="Zoom in">
            <ZoomIn />
          </Button>
        </div>
      </div>

      <div ref={scrollRef} className="min-h-0 flex-1 overflow-auto bg-viewer p-8">
        {error ? (
          <div className="flex h-full flex-col items-center justify-center gap-1.5 text-center text-sm text-muted">
            <ImageOff className="mb-1 h-6 w-6 text-faint" strokeWidth={1.5} />
            No preview for this page.
            <span className="text-small text-faint">{error.message}</span>
          </div>
        ) : !src ? (
          <div className="flex h-full items-center justify-center">
            <Spinner className="h-6 w-6" />
          </div>
        ) : (
          <div className="relative mx-auto bg-surface shadow-page" style={{ width: `${scalePct}%`, maxWidth: scalePct <= 100 ? 1100 : undefined }}>
            {/* eslint-disable-next-line @next/next/no-img-element -- blob: URL from authenticated fetch */}
            <img
              ref={imgRef}
              src={src}
              alt={`Page ${pageNumber}`}
              className="block h-auto w-full select-none bg-surface"
              draggable={false}
              onLoad={(e) => setRendered({ w: e.currentTarget.clientWidth, h: e.currentTarget.clientHeight })}
            />
            {scale > 0 && (
              <div className="absolute inset-0">
                {overlays.map((o) => {
                  const selected = o.id === selectedId;
                  const dashed = o.precision === "page" || o.precision === "block";
                  return o.boxes.map((b, i) => (
                    <div
                      key={`${o.id}-${i}`}
                      data-overlay-id={i === 0 ? o.id : undefined}
                      title={dashed ? `${o.label ?? ""} (approximate ${o.precision}-level location)` : o.label}
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelect(o.id);
                      }}
                      className={cn(
                        "absolute cursor-pointer transition-[border-color,background-color]",
                        o.kind === "entity"
                          ? cn("border bg-signal/12 border-signal hover:bg-signal/20", selected && "z-20 border-2 bg-signal/20")
                          : o.kind === "vision"
                            ? cn("border border-ink/60 hover:border-ink", selected && "z-10 border-2 border-signal hover:border-signal")
                          : o.kind === "table"
                            ? cn("border border-dashed border-ink/50 hover:border-ink/80", selected && "z-10 border-2 border-solid border-signal")
                            : cn("border border-ink/25 hover:border-ink/60", selected && "z-10 border-2 border-signal hover:border-signal"),
                        dashed && !selected && "border-dashed",
                      )}
                      style={{
                        left: b[0] * scale,
                        top: b[1] * scale,
                        width: Math.max(2, (b[2] - b[0]) * scale),
                        height: Math.max(2, (b[3] - b[1]) * scale),
                      }}
                    />
                  ));
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
