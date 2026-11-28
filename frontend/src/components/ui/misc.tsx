import * as React from "react";
import { Loader2, AlertCircle, Unplug } from "lucide-react";
import { cn } from "@/lib/utils";

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("h-4 w-4 animate-spin text-faint", className)} />;
}

export function Loading({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center justify-center py-12", className)}>
      <Spinner />
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: React.ReactNode;
  title: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-1 px-6 py-12 text-center", className)}>
      {icon && <div className="mb-2 text-faint [&_svg]:h-6 [&_svg]:w-6 [&_svg]:stroke-[1.5]">{icon}</div>}
      <p className="text-sm font-medium text-ink">{title}</p>
      {description && <p className="max-w-sm text-small text-muted">{description}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

/** Shown when a backend module/endpoint isn't deployed yet (404 route / 405 / 501). */
export function Unavailable({ what, className }: { what?: string; className?: string }) {
  return (
    <EmptyState
      icon={<Unplug />}
      title={what ? `${what} isn't available yet` : "This module's backend isn't available yet"}
      description="The API on this server doesn't provide this endpoint. Update the backend and reload the page."
      className={className}
    />
  );
}

export function ErrorBanner({ error, className }: { error: unknown; className?: string }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div className={cn("flex items-start gap-2 rounded-md border border-danger/40 bg-surface px-3 py-2 text-small text-danger", className)}>
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
      <span className="min-w-0 break-words">{msg}</span>
    </div>
  );
}

/** Neutral confirmation line (no green): ink text with a hairline. */
export function Notice({ children, className }: { children: React.ReactNode; className?: string }) {
  if (!children) return null;
  return <div className={cn("rounded-md border border-line bg-surface px-3 py-2 text-small text-ink", className)}>{children}</div>;
}

/** Page container: 1240px content width, 32px side padding. */
export function Page({ className, wide, ...props }: React.HTMLAttributes<HTMLDivElement> & { wide?: boolean }) {
  return <div className={cn("mx-auto w-full px-8 pt-8 pb-16", wide ? "max-w-[1440px]" : "max-w-[1304px]", className)} {...props} />;
}

export function PageHeader({
  title,
  description,
  actions,
  back,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  back?: React.ReactNode;
}) {
  return (
    <div className="mb-7">
      {back && <div className="mb-3">{back}</div>}
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h1 className="text-title text-ink">{title}</h1>
          {description && <p className="mt-2 text-sm text-muted">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}

export function Table({ className, ...props }: React.TableHTMLAttributes<HTMLTableElement>) {
  return (
    <div className="overflow-x-auto">
      <table className={cn("w-full border-collapse text-left text-sm", className)} {...props} />
    </div>
  );
}

export function Th({ className, ...props }: React.ThHTMLAttributes<HTMLTableCellElement>) {
  return <th className={cn("h-9 border-b border-line bg-fill px-3 text-xs font-medium whitespace-nowrap text-muted first:pl-4 last:pr-4", className)} {...props} />;
}

export function Td({ className, ...props }: React.TdHTMLAttributes<HTMLTableCellElement>) {
  return <td className={cn("h-10 border-b border-line px-3 py-1.5 align-middle text-ink first:pl-4 last:pr-4", className)} {...props} />;
}

/** Table row with hover fill; `selected` draws the orange pointer on the left edge. */
export function Tr({ className, selected, ...props }: React.HTMLAttributes<HTMLTableRowElement> & { selected?: boolean }) {
  return (
    <tr
      className={cn(
        "transition-colors hover:bg-fill [&:last-child>td]:border-b-0",
        selected && "bg-fill [&>td:first-child]:shadow-[inset_2px_0_0_var(--color-signal)]",
        className,
      )}
      {...props}
    />
  );
}

/** Mono text for ids, hashes, sizes, durations. */
export function Mono({ className, ...props }: React.HTMLAttributes<HTMLSpanElement>) {
  return <span className={cn("font-mono text-code whitespace-nowrap tabular-nums", className)} {...props} />;
}

/** Pagination footer under a table. */
export function Pager({
  offset,
  limit,
  total,
  onChange,
}: {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit && offset === 0) return null;
  return (
    <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-small text-muted">
      <span className="tabular-nums">
        {total ? offset + 1 : 0}–{Math.min(offset + limit, total)} of {total}
      </span>
      <div className="flex gap-1.5">
        <button
          className="h-7 rounded-md border border-line-strong bg-surface px-2.5 text-ink hover:bg-fill disabled:opacity-40"
          disabled={offset === 0}
          onClick={() => onChange(Math.max(0, offset - limit))}
        >
          Previous
        </button>
        <button
          className="h-7 rounded-md border border-line-strong bg-surface px-2.5 text-ink hover:bg-fill disabled:opacity-40"
          disabled={offset + limit >= total}
          onClick={() => onChange(offset + limit)}
        >
          Next
        </button>
      </div>
    </div>
  );
}
