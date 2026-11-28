import * as React from "react";
import { AlertCircle, Check } from "lucide-react";
import { cn } from "@/lib/utils";

/** Compact 4px-radius tag with a hairline border. No tinted backgrounds. */
export function Chip({ className, mono, ...props }: React.HTMLAttributes<HTMLSpanElement> & { mono?: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center gap-1 rounded-sm border border-line bg-surface px-1.5 text-xs whitespace-nowrap text-muted [&_svg]:h-3 [&_svg]:w-3",
        mono && "font-mono text-[12px]",
        className,
      )}
      {...props}
    />
  );
}

const STATUS_LABEL: Record<string, string> = {
  pending: "Pending",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
};

/** Job / execution status as plain text with a small mark. */
export function Status({ status, className, label }: { status: string; className?: string; label?: string }) {
  const text = label ?? STATUS_LABEL[status] ?? status.charAt(0).toUpperCase() + status.slice(1);
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-small whitespace-nowrap",
        status === "completed" && "text-ink",
        status === "running" && "font-medium text-signal",
        status === "pending" && "text-faint",
        status === "failed" && "font-medium text-danger",
        !STATUS_LABEL[status] && "text-muted",
        className,
      )}
    >
      {status === "completed" && <Check className="h-3.5 w-3.5" strokeWidth={2.25} />}
      {status === "running" && <span className="h-1.5 w-1.5 animate-signal-pulse rounded-full bg-signal" />}
      {status === "pending" && <span className="h-1.5 w-1.5 rounded-full border border-faint" />}
      {status === "failed" && <AlertCircle className="h-3.5 w-3.5" strokeWidth={2} />}
      {text}
    </span>
  );
}

/** Small count shown next to a tab label. */
export function Count({ children, signal, className }: { children: React.ReactNode; signal?: boolean; className?: string }) {
  return (
    <span className={cn("font-mono text-xs tabular-nums", signal ? "text-signal" : "text-faint", className)}>{children}</span>
  );
}
