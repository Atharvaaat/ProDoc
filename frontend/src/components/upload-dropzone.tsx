"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { AlertCircle, ArrowUpFromLine, Check, Copy } from "lucide-react";
import { api, errorMessage, type Document } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { cn, formatBytes } from "@/lib/utils";
import { Select } from "@/components/ui/form";
import { Spinner } from "@/components/ui/misc";

interface UploadItem {
  key: string;
  name: string;
  size: number;
  status: "uploading" | "done" | "error";
  doc?: Document;
  error?: string;
}

const TYPES = "PDF, DOCX, PPTX, XLSX, images, EPUB, text, audio, video";

export function UploadDropzone({
  onUploaded,
  collectionId,
  className,
}: {
  onUploaded?: (doc: Document) => void;
  /** Upload straight into a collection (form field collection_id). */
  collectionId?: string;
  className?: string;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [template, setTemplate] = useState("");
  const [items, setItems] = useState<UploadItem[]>([]);
  const templates = useApi(() => api.listTemplates(), []);

  const update = (key: string, patch: Partial<UploadItem>) =>
    setItems((prev) => prev.map((it) => (it.key === key ? { ...it, ...patch } : it)));

  const handleFiles = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    const batch = list.map((f, i) => ({ key: `${Date.now()}-${i}-${f.name}`, file: f }));
    setItems((prev) => [...batch.map((b) => ({ key: b.key, name: b.file.name, size: b.file.size, status: "uploading" as const })), ...prev].slice(0, 20));
    // Small concurrency keeps the backend responsive.
    const queue = [...batch];
    const worker = async () => {
      while (queue.length) {
        const it = queue.shift()!;
        try {
          const doc = await api.uploadDocument(it.file, template || undefined, collectionId);
          update(it.key, { status: "done", doc });
          onUploaded?.(doc);
        } catch (e) {
          update(it.key, { status: "error", error: errorMessage(e) });
        }
      }
    };
    await Promise.all([worker(), worker(), worker()]);
  };

  const tpl = templates.data?.find((t) => t.id === template);

  return (
    <div className={cn("space-y-3", className)}>
      <div
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          handleFiles(e.dataTransfer.files);
        }}
        className={cn(
          "flex cursor-pointer items-center gap-4 rounded-md border border-dashed px-5 py-7 transition-colors",
          drag ? "border-signal bg-fill" : "border-line-strong hover:border-ink/50 hover:bg-fill",
        )}
      >
        <span className={cn("flex h-9 w-9 shrink-0 items-center justify-center rounded-md border", drag ? "border-signal text-signal" : "border-line-strong text-ink")}>
          <ArrowUpFromLine className="h-4 w-4" strokeWidth={1.75} />
        </span>
        <div className="min-w-0">
          <div className="text-sm font-medium text-ink">Drop files here or click to choose</div>
          <div className="truncate text-small text-muted">{TYPES}</div>
        </div>
        <input
          ref={inputRef}
          type="file"
          multiple
          className="hidden"
          onChange={(e) => {
            if (e.target.files) handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <label htmlFor="upload-template" className="text-small font-medium text-ink">
          Run on upload
        </label>
        <Select id="upload-template" value={template} onChange={(e) => setTemplate(e.target.value)} className="h-8 w-60 text-small">
          <option value="">Nothing, just store</option>
          {templates.data?.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </Select>
        {tpl && <span className="min-w-0 flex-1 truncate text-small text-muted">{tpl.description}</span>}
      </div>

      {items.length > 0 && (
        <ul className="divide-y divide-line rounded-md border border-line">
          {items.map((it) => (
            <li key={it.key} className="flex h-10 items-center gap-3 px-3 text-sm">
              <span className="flex w-4 justify-center">
                {it.status === "uploading" && <Spinner className="h-3.5 w-3.5 text-signal" />}
                {it.status === "done" && !it.doc?.duplicate && <Check className="h-3.5 w-3.5 text-ink" strokeWidth={2.25} />}
                {it.status === "done" && it.doc?.duplicate && <Copy className="h-3.5 w-3.5 text-muted" />}
                {it.status === "error" && <AlertCircle className="h-3.5 w-3.5 text-danger" />}
              </span>
              <span className="min-w-0 flex-1 truncate">
                {it.doc ? (
                  <Link href={`/documents/${it.doc.id}`} className="text-ink underline-offset-2 hover:underline">
                    {it.name}
                  </Link>
                ) : (
                  it.name
                )}
              </span>
              <span className="font-mono text-code text-faint">{formatBytes(it.size)}</span>
              <span className="w-56 truncate text-right text-small text-muted">
                {it.status === "uploading" && "Uploading"}
                {it.status === "done" && (it.doc?.duplicate ? "Already stored" : "Stored")}
                {it.status === "done" && it.doc?.execution_id && ", workflow started"}
                {it.status === "error" && <span className="text-danger">{it.error}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
