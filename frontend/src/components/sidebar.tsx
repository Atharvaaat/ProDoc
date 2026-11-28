"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  Archive,
  AudioLines,
  Boxes,
  Cpu,
  FileText,
  FolderClosed,
  KeyRound,
  Languages,
  LayoutGrid,
  LayoutTemplate,
  ListChecks,
  Plug,
  Repeat,
  ScanEye,
  ScanText,
  ShieldCheck,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { api, getWorkspaceId, setWorkspaceId } from "@/lib/api";

interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
}

export const NAV: { title: string; items: NavItem[] }[] = [
  {
    title: "Workspace",
    items: [
      { label: "Overview", href: "/", icon: LayoutGrid },
      { label: "Documents", href: "/documents", icon: FileText },
      { label: "Collections", href: "/collections", icon: FolderClosed },
      { label: "Jobs", href: "/jobs", icon: ListChecks },
    ],
  },
  {
    title: "Processing",
    items: [
      { label: "OCR & extraction", href: "/modules/ocr", icon: ScanText },
      { label: "PII & redaction", href: "/modules/pii", icon: ShieldCheck },
      { label: "Translation", href: "/modules/translation", icon: Languages },
      { label: "Vision", href: "/modules/vision", icon: ScanEye },
      { label: "Audio & video", href: "/modules/media", icon: AudioLines },
      { label: "Conversion", href: "/modules/conversion", icon: Repeat },
    ],
  },
  {
    title: "Automation",
    items: [
      { label: "Studio", href: "/studio", icon: Workflow },
      { label: "Templates", href: "/templates", icon: LayoutTemplate },
    ],
  },
  {
    title: "Data",
    items: [
      { label: "Connections", href: "/connections", icon: Plug },
      { label: "Artifacts", href: "/artifacts", icon: Archive },
    ],
  },
  {
    title: "Platform",
    items: [
      { label: "Engines", href: "/engines", icon: Boxes },
      { label: "Models & providers", href: "/integrations", icon: Cpu },
      { label: "API & keys", href: "/developers", icon: KeyRound },
    ],
  },
];

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function Sidebar() {
  const pathname = usePathname();
  const [health, setHealth] = useState<"ok" | "down" | "unknown">("unknown");
  const [version, setVersion] = useState<string>("");
  const [ws, setWs] = useState("default");

  useEffect(() => {
    // Read persisted workspace after mount (localStorage is browser-only).
    const id = getWorkspaceId();
    const t = setTimeout(() => setWs(id), 0);
    return () => clearTimeout(t);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const check = () =>
      api
        .health()
        .then((h) => {
          if (cancelled) return;
          setHealth(h.status === "ok" ? "ok" : "down");
          setVersion(h.version);
        })
        .catch(() => !cancelled && setHealth("down"));
    check();
    const t = setInterval(check, 15000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, []);

  return (
    <aside className="flex h-full w-[232px] shrink-0 flex-col border-r border-line bg-ground">
      <div className="px-5 pt-5 pb-3">
        <Link href="/" className="inline-flex items-center gap-2 rounded-sm" aria-label="ProDoc overview">
          <span aria-hidden className="h-[14px] w-[6px] bg-signal" />
          <span className="text-[18px] leading-none font-semibold tracking-[-0.01em] text-ink">ProDoc</span>
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 pb-4">
        {NAV.map((g) => (
          <div key={g.title} className="mt-4 first:mt-2">
            <div className="px-2 pb-1 text-xs text-faint">{g.title}</div>
            <ul>
              {g.items.map((item) => {
                const Icon = item.icon;
                const active = isActive(pathname, item.href);
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "relative flex h-8 items-center gap-2.5 rounded-md px-2 text-sm transition-colors",
                        active
                          ? "bg-surface font-medium text-ink before:absolute before:top-1.5 before:bottom-1.5 before:left-0 before:w-0.5 before:bg-signal"
                          : "text-muted hover:bg-black/[0.04] hover:text-ink",
                      )}
                    >
                      <Icon className={cn("h-4 w-4 shrink-0", active ? "text-ink" : "text-faint")} strokeWidth={1.75} />
                      <span className="truncate">{item.label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="space-y-2.5 border-t border-line px-4 py-3">
        <label className="block">
          <span className="mb-1 block text-xs text-faint">Workspace</span>
          <input
            value={ws}
            onChange={(e) => setWs(e.target.value)}
            onBlur={() => {
              if (ws.trim() !== getWorkspaceId()) {
                setWorkspaceId(ws);
                window.location.reload();
              }
            }}
            onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
            className="h-7 w-full rounded-md border border-line-strong bg-surface px-2 font-mono text-code text-ink focus:border-signal focus:outline-none"
          />
        </label>
        <div className="flex items-center gap-2 text-xs text-muted">
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              health === "ok" ? "bg-ink" : health === "down" ? "bg-danger" : "border border-faint",
            )}
          />
          {health === "ok" ? (
            <span>
              API connected{version && <span className="font-mono text-faint"> v{version}</span>}
            </span>
          ) : health === "down" ? (
            <span className="text-danger">API unreachable</span>
          ) : (
            "Checking API"
          )}
        </div>
      </div>
    </aside>
  );
}
