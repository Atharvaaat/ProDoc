import type { EngineInfo } from "./api";

/** Human label for an engine id, falling back to the id itself. */
export function engineLabel(engines: EngineInfo[] | undefined, id: string): string {
  return engines?.find((e) => e.engine_id === id)?.name ?? id;
}

const SHORT: Record<string, string> = {
  ocr: "OCR",
  classify: "Classify",
  pii: "PII",
  redact: "Redact",
  vision: "Vision",
  translate: "Translate",
  convert: "Convert",
  media: "Transcribe",
};

/** Compact label for toolbars. */
export function engineShortLabel(e: EngineInfo): string {
  return SHORT[e.engine_id] ?? e.name;
}
