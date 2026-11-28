import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// Teach tailwind-merge the custom type scale and colours from globals.css, otherwise it reads
// `text-small` as a colour and drops it when a `text-ink` follows.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["small", "section", "title", "figure", "code"],
      color: ["ground", "surface", "ink", "muted", "faint", "line", "line-strong", "fill", "viewer", "signal", "danger"],
      shadow: ["dialog", "page"],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatBytes(n: number | null | undefined): string {
  if (n == null) return "—";
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = n / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

/** Backend timestamps may be naive (no TZ) — treat those as UTC. */
export function parseDate(s: string | null | undefined): Date | null {
  if (!s) return null;
  const hasTz = /[zZ]|[+-]\d\d:?\d\d$/.test(s);
  const d = new Date(hasTz ? s : `${s}Z`);
  return isNaN(d.getTime()) ? null : d;
}

export function formatDate(s: string | null | undefined): string {
  const d = parseDate(s);
  if (!d) return "—";
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function timeAgo(s: string | null | undefined): string {
  const d = parseDate(s);
  if (!d) return "—";
  const sec = Math.round((Date.now() - d.getTime()) / 1000);
  if (sec < 5) return "just now";
  if (sec < 60) return `${sec}s ago`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  return `${Math.floor(sec / 86400)}d ago`;
}

export function formatDuration(start: string | null | undefined, end: string | null | undefined): string {
  const a = parseDate(start);
  if (!a) return "—";
  const b = parseDate(end) ?? new Date();
  const ms = b.getTime() - a.getTime();
  if (ms < 0) return "—";
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  const m = Math.floor(ms / 60_000);
  return `${m}m ${Math.round((ms % 60_000) / 1000)}s`;
}

export function pct(n: number | null | undefined): string {
  if (n == null) return "—";
  return `${Math.round(n * 100)}%`;
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** Last path segment of an artifact path / object key. */
export function basename(p: string): string {
  const parts = p.replace(/\/+$/, "").split("/");
  return parts[parts.length - 1] || p;
}

// Acronyms that must stay upper-case when humanizing ids like "US_SSN" or "PAN".
const ACRONYMS = new Set(["PAN", "SSN", "US", "IBAN", "IFSC", "IP", "PII", "OCR", "PDF", "API", "URL", "ID"]);

export function humanize(s: string): string {
  const raw = s.replace(/[_-]+/g, " ").trim();
  if (raw !== raw.toUpperCase()) return raw.charAt(0).toUpperCase() + raw.slice(1);
  // EMAIL → Email, CREDIT_CARD → Credit card, US_SSN → US SSN, IP_ADDRESS → IP address
  const words = raw.split(/\s+/).map((w, i) =>
    ACRONYMS.has(w) ? w : i === 0 ? w.charAt(0) + w.slice(1).toLowerCase() : w.toLowerCase());
  return words.join(" ");
}
