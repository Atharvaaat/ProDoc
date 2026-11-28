import * as React from "react";
import { cn } from "@/lib/utils";

/** White surface with a hairline border. The only "box" in the system. */
export function Panel({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-md border border-line bg-surface", className)} {...props} />;
}

/** Header row inside a panel: section title + optional description on the left, actions on the right. */
export function PanelHeader({
  title,
  description,
  actions,
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex min-h-12 items-center justify-between gap-4 border-b border-line px-4 py-2.5", className)}>
      <div className="min-w-0">
        <h2 className="text-section text-ink">{title}</h2>
        {description && <p className="text-small text-muted">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

/** Section heading outside panels (on the aluminium ground). */
export function SectionTitle({
  title,
  description,
  actions,
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("mb-3 flex items-end justify-between gap-4", className)}>
      <div className="min-w-0">
        <h2 className="text-section text-ink">{title}</h2>
        {description && <p className="text-small text-muted">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

/**
 * Readout: one panel divided by hairline rules into figures. Values are 32px tabular; a figure can
 * be flagged `signal` to turn orange (e.g. running jobs > 0).
 */
export function Readout({
  figures,
  className,
}: {
  figures: { label: React.ReactNode; value: React.ReactNode; signal?: boolean; hint?: React.ReactNode }[];
  className?: string;
}) {
  return (
    <Panel className={cn("grid divide-x divide-line", className)} style={{ gridTemplateColumns: `repeat(${figures.length}, minmax(0, 1fr))` }}>
      {figures.map((f, i) => (
        <div key={i} className="min-w-0 px-5 py-4">
          <div className={cn("text-figure tabular-nums", f.signal ? "text-signal" : "text-ink")}>{f.value}</div>
          <div className="mt-2 truncate text-small text-muted">
            {f.label}
            {f.hint && <span className="text-faint"> · {f.hint}</span>}
          </div>
        </div>
      ))}
    </Panel>
  );
}

/** Horizontal bars as HTML rows: label, bar (% width), value in its own column. */
export function Bars({
  rows,
  highlight,
  format = (v: number) => String(v),
  labelWidth = "10rem",
  className,
  onSelect,
}: {
  rows: { key: string; label: React.ReactNode; value: number; hint?: React.ReactNode }[];
  highlight?: string;
  format?: (v: number) => string;
  labelWidth?: string;
  className?: string;
  onSelect?: (key: string) => void;
}) {
  const max = Math.max(1e-9, ...rows.map((r) => r.value));
  return (
    <ul className={cn("space-y-1.5", className)}>
      {rows.map((r) => {
        const hot = r.key === highlight;
        const Row = onSelect ? "button" : "div";
        return (
          <li key={r.key}>
            <Row
              {...(onSelect ? { type: "button" as const, onClick: () => onSelect(r.key) } : {})}
              className={cn(
                "grid w-full items-center gap-3 text-left text-small",
                onSelect && "rounded-sm hover:bg-fill",
              )}
              style={{ gridTemplateColumns: `${labelWidth} minmax(0,1fr) 4.5rem` }}
            >
              <span className={cn("truncate", hot ? "font-medium text-ink" : "text-muted")}>{r.label}</span>
              <span className="h-2 bg-fill">
                <span className={cn("block h-2", hot ? "bg-signal" : "bg-ink/70")} style={{ width: `${Math.max(1.5, (r.value / max) * 100)}%` }} />
              </span>
              <span className="text-right font-mono text-code tabular-nums text-ink">{format(r.value)}</span>
            </Row>
          </li>
        );
      })}
    </ul>
  );
}

/** Definition list: label / value rows separated by hairlines. */
export function Facts({ items, className }: { items: [React.ReactNode, React.ReactNode][]; className?: string }) {
  return (
    <dl className={cn("divide-y divide-line text-small", className)}>
      {items.map(([k, v], i) => (
        <div key={i} className="grid grid-cols-[9rem_minmax(0,1fr)] gap-3 py-2">
          <dt className="text-muted">{k}</dt>
          <dd className="min-w-0 break-words text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
