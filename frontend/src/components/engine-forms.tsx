"use client";

import Link from "next/link";
import type { EngineInfo, Integration } from "@/lib/api";
import { Segmented, SegmentedButton } from "@/components/ui/button";
import { Field, Hint, Input, Label, Select, Textarea } from "@/components/ui/form";
import { SchemaHint } from "@/components/schema-view";
import { OcrProviderSelect, type OcrOptions } from "@/components/ocr-provider-select";

/** Provider + config for one engine run. `provider: null` = engine default. */
export interface RunSpec {
  provider: string | null;
  config: Record<string, unknown>;
  /** Raw text fields kept for editing (JSON config, glossary, labels, pages). */
  text: Record<string, string>;
}

export const LANGUAGES: [string, string][] = [
  ["en", "English"],
  ["es", "Spanish"],
  ["fr", "French"],
  ["de", "German"],
  ["it", "Italian"],
  ["pt", "Portuguese"],
  ["nl", "Dutch"],
  ["pl", "Polish"],
  ["ru", "Russian"],
  ["uk", "Ukrainian"],
  ["tr", "Turkish"],
  ["ar", "Arabic"],
  ["he", "Hebrew"],
  ["hi", "Hindi"],
  ["bn", "Bengali"],
  ["ta", "Tamil"],
  ["ur", "Urdu"],
  ["zh", "Chinese"],
  ["ja", "Japanese"],
  ["ko", "Korean"],
  ["vi", "Vietnamese"],
  ["th", "Thai"],
  ["id", "Indonesian"],
  ["sv", "Swedish"],
  ["da", "Danish"],
  ["fi", "Finnish"],
  ["no", "Norwegian"],
  ["cs", "Czech"],
  ["el", "Greek"],
  ["ro", "Romanian"],
  ["hu", "Hungarian"],
];

export const VISION_TASKS: [string, string][] = [
  ["detect", "Detect objects"],
  ["describe", "Describe pages"],
  ["extract_images", "Extract images"],
  ["faces", "Faces and ID documents"],
  ["charts", "Charts and diagrams"],
];

export const MEDIA_TASKS: [string, string][] = [
  ["transcribe", "Transcribe speech"],
  ["frames", "Extract frames"],
];

export const CONVERT_FORMATS: [string, string][] = [
  ["docx", "Word (DOCX)"],
  ["markdown", "Markdown"],
  ["html", "HTML"],
  ["json", "JSON"],
  ["epub", "EPUB"],
  ["txt", "Plain text"],
  ["searchable_pdf", "Searchable PDF"],
  ["pdf", "PDF (office, image, e-book)"],
];

/** Conversion formats that are valid for a document kind (invalid combos fail the job). */
export function formatsFor(kind?: string | null): [string, string][] {
  if (!kind) return CONVERT_FORMATS;
  if (kind === "office") return CONVERT_FORMATS.filter(([f]) => f === "pdf");
  if (kind === "pdf" || kind === "image") return CONVERT_FORMATS.filter(([f]) => f !== "pdf");
  if (kind === "ebook" || kind === "text") return CONVERT_FORMATS.filter(([f]) => !["pdf", "searchable_pdf"].includes(f));
  return [];
}

/** Engines with a purpose-built form; everything else gets provider + JSON. */
const SPECIAL = new Set(["ocr", "translate", "vision", "media", "convert"]);

export function defaultSpec(engineId: string, kind?: string | null): RunSpec {
  switch (engineId) {
    case "ocr":
      return { provider: null, config: { ocr_mode: "fallback" }, text: {} };
    case "translate":
      return { provider: null, config: { target_language: "en" }, text: {} };
    case "vision":
      return { provider: null, config: { task: "detect" }, text: {} };
    case "media":
      return { provider: null, config: { task: "transcribe" }, text: {} };
    case "convert":
      return { provider: null, config: { format: formatsFor(kind)[0]?.[0] ?? "docx" }, text: {} };
    default:
      return { provider: null, config: {}, text: { json: "{}" } };
  }
}

function parsePages(s: string): number[] | string {
  const list = s
    .split(/[,\s]+/)
    .filter(Boolean)
    .flatMap((part) => {
      const m = part.match(/^(\d+)-(\d+)$/);
      if (m) {
        const out: number[] = [];
        for (let i = Number(m[1]); i <= Number(m[2]); i++) out.push(i);
        return out;
      }
      return [Number(part)];
    });
  if (list.some((n) => !Number.isInteger(n) || n < 1)) return "Pages must be numbers or ranges, e.g. 1, 3-5";
  return list;
}

/** Build the final {provider, config} or return an error message. */
export function finalizeSpec(engineId: string, spec: RunSpec): { provider: string | null; config: Record<string, unknown> } | string {
  const config: Record<string, unknown> = { ...spec.config };
  const t = spec.text;
  if (!SPECIAL.has(engineId)) {
    try {
      const v = (t.json ?? "").trim() ? JSON.parse(t.json) : {};
      if (typeof v !== "object" || v === null || Array.isArray(v)) return "Config must be a JSON object";
      return { provider: spec.provider || null, config: v };
    } catch (e) {
      return `Invalid JSON config: ${e instanceof Error ? e.message : String(e)}`;
    }
  }
  if (engineId === "ocr") {
    if (t.dpi?.trim()) {
      const n = Number(t.dpi);
      if (!Number.isFinite(n) || n < 50 || n > 1200) return "DPI must be a number between 50 and 1200";
      config.dpi = Math.round(n);
    }
    if (t.language?.trim()) config.language = t.language.trim();
    if (t.pages?.trim()) {
      const p = parsePages(t.pages);
      if (typeof p === "string") return p;
      config.pages = p;
    }
  }
  if (engineId === "translate") {
    if (!config.target_language) return "Choose a target language";
    if (!config.source_language) delete config.source_language;
    if (t.glossary?.trim()) {
      const g: Record<string, string> = {};
      for (const line of t.glossary.split("\n")) {
        if (!line.trim()) continue;
        const m = line.split(/\s*(?:=|→|->)\s*/);
        if (m.length !== 2 || !m[0] || !m[1]) return `Glossary lines must look like "term = translation" (got "${line.trim()}")`;
        g[m[0].trim()] = m[1].trim();
      }
      config.glossary = g;
    }
  }
  if (engineId === "vision") {
    if (config.task === "detect" && t.labels?.trim()) config.labels = t.labels.split(",").map((x) => x.trim()).filter(Boolean);
    if (t.pages?.trim()) {
      const p = parsePages(t.pages);
      if (typeof p === "string") return p;
      config.pages = p;
    }
  }
  if (engineId === "media" && t.language?.trim()) config.language = t.language.trim();
  // Frame extraction needs no model: use the builtin provider unless one was chosen.
  if (engineId === "media" && config.task === "frames" && !spec.provider) return { provider: "builtin", config };
  return { provider: spec.provider || null, config };
}

/** Integrations usable as a provider for an engine (e.g. anthropic / openai_compatible). */
function IntegrationOptions({ integrations, types }: { integrations: Integration[] | undefined; types: string[] }) {
  const list = (integrations ?? []).filter((i) => types.includes(i.provider_type));
  if (!list.length) return null;
  return (
    <optgroup label="Integrations">
      {list.map((i) => (
        <option key={i.id} value={i.id} disabled={!i.enabled}>
          {i.name}
          {i.enabled ? "" : " (disabled)"}
        </option>
      ))}
    </optgroup>
  );
}

function EngineProviderOptions({ engine, skip = [] }: { engine?: EngineInfo; skip?: string[] }) {
  return (
    <>
      {engine?.providers
        .filter((p) => !skip.includes(p.name) && !(p as { requires_integration?: boolean }).requires_integration)
        .map((p) => (
          <option key={p.name} value={p.name} disabled={!p.available}>
            {p.name}
            {p.available ? "" : " (not installed)"}
          </option>
        ))}
    </>
  );
}

const integrationsHint = (
  <>
    Add model endpoints in{" "}
    <Link href="/integrations" className="text-ink underline underline-offset-2">
      Models &amp; providers
    </Link>
    .
  </>
);

/** Fields for one engine's run configuration. Controlled by `spec` / `onChange`. */
export function EngineConfigFields({
  engineId,
  engine,
  spec,
  onChange,
  ocrOpts,
  compact,
  docKind,
}: {
  /** Kind of the target document, when known (limits conversion formats). */
  docKind?: string | null;
  engineId: string;
  engine?: EngineInfo;
  spec: RunSpec;
  onChange: (s: RunSpec) => void;
  ocrOpts: OcrOptions;
  /** Narrow layout (side panels): one column. */
  compact?: boolean;
}) {
  const set = (patch: Record<string, unknown>) => onChange({ ...spec, config: { ...spec.config, ...patch } });
  const setText = (k: string, v: string) => onChange({ ...spec, text: { ...spec.text, [k]: v } });
  const setProvider = (v: string) => onChange({ ...spec, provider: v || null });
  const grid = compact ? "grid gap-3" : "grid grid-cols-2 gap-3";
  const integs = ocrOpts.integrations;

  if (engineId === "ocr") {
    const defaultInteg = integs?.find((i) => i.is_default && i.enabled);
    const mode = (spec.config.ocr_mode as string) ?? "fallback";
    return (
      <div className="space-y-4">
        <Field label="Provider" hint={integrationsHint}>
          <OcrProviderSelect value={spec.provider ?? defaultInteg?.id ?? "auto"} onChange={setProvider} opts={ocrOpts} engine={engine} />
        </Field>
        <div>
          <Label>Mode</Label>
          <Segmented className="w-full [&>*]:flex-1">
            <SegmentedButton active={mode === "fallback"} onClick={() => set({ ocr_mode: "fallback" })} className="justify-center">
              Fallback
            </SegmentedButton>
            <SegmentedButton active={mode === "force"} onClick={() => set({ ocr_mode: "force" })} className="justify-center">
              Force
            </SegmentedButton>
          </Segmented>
          <Hint>{mode === "fallback" ? "OCR only pages without a text layer." : "OCR every page, replacing any text layer."}</Hint>
        </div>
        <div className={compact ? "grid grid-cols-2 gap-3" : "grid grid-cols-3 gap-3"}>
          <Field label="DPI">
            <Input type="number" placeholder="200" value={spec.text.dpi ?? ""} onChange={(e) => setText("dpi", e.target.value)} className="font-mono text-code" />
          </Field>
          <Field label="Language">
            <Input placeholder="eng" value={spec.text.language ?? ""} onChange={(e) => setText("language", e.target.value)} />
          </Field>
          {!compact && (
            <Field label="Pages">
              <Input placeholder="All" value={spec.text.pages ?? ""} onChange={(e) => setText("pages", e.target.value)} className="font-mono text-code" />
            </Field>
          )}
        </div>
      </div>
    );
  }

  if (engineId === "translate") {
    return (
      <div className="space-y-4">
        <div className={grid}>
          <Field label="Target language">
            <Select value={(spec.config.target_language as string) ?? ""} onChange={(e) => set({ target_language: e.target.value })}>
              {LANGUAGES.map(([c, n]) => (
                <option key={c} value={c}>
                  {n} ({c})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Source language">
            <Select value={(spec.config.source_language as string) ?? ""} onChange={(e) => set({ source_language: e.target.value })}>
              <option value="">Detect automatically</option>
              {LANGUAGES.map(([c, n]) => (
                <option key={c} value={c}>
                  {n} ({c})
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Provider" hint={integrationsHint}>
          <Select value={spec.provider ?? ""} onChange={(e) => setProvider(e.target.value)}>
            <option value="">Auto (default model integration, else NLLB)</option>
            <option value="nllb">NLLB-200, local</option>
            <IntegrationOptions integrations={integs} types={["anthropic", "openai_compatible"]} />
          </Select>
        </Field>
        <Field label="Glossary" hint="One pair per line: term = translation. Used by model providers.">
          <Textarea rows={3} value={spec.text.glossary ?? ""} onChange={(e) => setText("glossary", e.target.value)} placeholder="Invoice = Facture" />
        </Field>
      </div>
    );
  }

  if (engineId === "vision") {
    const task = (spec.config.task as string) ?? "detect";
    return (
      <div className="space-y-4">
        <div className={grid}>
          <Field label="Task">
            <Select value={task} onChange={(e) => set({ task: e.target.value })}>
              {VISION_TASKS.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Provider">
            <Select value={spec.provider ?? ""} onChange={(e) => setProvider(e.target.value)}>
              <option value="">Auto</option>
              <EngineProviderOptions engine={engine} skip={["auto"]} />
              {!engine && (
                <>
                  <option value="builtin">builtin</option>
                  <option value="yolo">yolo</option>
                </>
              )}
              <IntegrationOptions integrations={integs} types={["anthropic", "openai_compatible"]} />
            </Select>
          </Field>
        </div>
        {task === "detect" && (
          <Field label="Labels" hint="Comma-separated object types. Leave empty to find everything notable.">
            <Input value={spec.text.labels ?? ""} onChange={(e) => setText("labels", e.target.value)} placeholder="signature, stamp, logo" />
          </Field>
        )}
        {!compact && (
          <Field label="Pages">
            <Input placeholder="All" value={spec.text.pages ?? ""} onChange={(e) => setText("pages", e.target.value)} className="font-mono text-code" />
          </Field>
        )}
      </div>
    );
  }

  if (engineId === "media") {
    const task = (spec.config.task as string) ?? "transcribe";
    return (
      <div className="space-y-4">
        <div className={grid}>
          <Field label="Task">
            <Select value={task} onChange={(e) => set({ task: e.target.value })}>
              {MEDIA_TASKS.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Spoken language">
            <Input value={spec.text.language ?? ""} onChange={(e) => setText("language", e.target.value)} placeholder="Detect automatically" />
          </Field>
        </div>
        {task === "transcribe" && (
          <Field label="Provider" hint={integrationsHint}>
            <Select value={spec.provider ?? ""} onChange={(e) => setProvider(e.target.value)}>
              <option value="">Auto (faster-whisper if installed)</option>
              <option value="faster_whisper">faster-whisper, local</option>
              <IntegrationOptions integrations={integs} types={["openai_compatible"]} />
            </Select>
          </Field>
        )}
      </div>
    );
  }

  if (engineId === "convert") {
    return (
      <Field
        label="Format"
        hint={docKind === "office" ? "Office documents convert to PDF with LibreOffice." : "Formats other than PDF read the document model, so run OCR first."}
      >
        <Select value={(spec.config.format as string) ?? "docx"} onChange={(e) => set({ format: e.target.value })}>
          {formatsFor(docKind).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </Select>
      </Field>
    );
  }

  return <GenericFields engine={engine} spec={spec} onChange={onChange} />;
}

function GenericFields({ engine, spec, onChange }: { engine?: EngineInfo; spec: RunSpec; onChange: (s: RunSpec) => void }) {
  return (
    <div className="space-y-4">
      {!!engine?.providers.length && (
        <Field label="Provider">
          <Select value={spec.provider ?? ""} onChange={(e) => onChange({ ...spec, provider: e.target.value || null })}>
            <option value="">Default{engine.default_provider ? ` (${engine.default_provider})` : ""}</option>
            {engine.providers.map((p) => (
              <option key={p.name} value={p.name} disabled={!p.available}>
                {p.name}
                {p.available ? "" : " (unavailable)"}
              </option>
            ))}
          </Select>
        </Field>
      )}
      {(engine?.configurable ?? true) && (
        <div>
          <Label>Config (JSON)</Label>
          <Textarea rows={5} value={spec.text.json ?? "{}"} onChange={(e) => onChange({ ...spec, text: { ...spec.text, json: e.target.value } })} spellCheck={false} />
          <details className="mt-2">
            <summary className="cursor-pointer text-small text-muted select-none hover:text-ink">Available options</summary>
            <SchemaHint schema={engine?.config_schema} className="mt-2" />
          </details>
        </div>
      )}
      {!!engine?.requires.length && <p className="text-small text-muted">Requires output from: {engine.requires.join(", ")}</p>}
    </div>
  );
}

/** Engines whose run needs a choice from the user (opens the dialog instead of a quick run). */
export const needsDialog = (e: EngineInfo) =>
  SPECIAL.has(e.engine_id) || (Array.isArray(e.config_schema?.required) && (e.config_schema.required as unknown[]).length > 0);
