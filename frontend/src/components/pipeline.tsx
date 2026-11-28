import type { WorkflowDefinition } from "@/lib/api";

/** Engine chain as mono text: ocr → pii → redact. */
export function Pipeline({ def }: { def: WorkflowDefinition | undefined }) {
  const nodes = def?.nodes ?? [];
  return (
    <span className="flex flex-wrap items-center gap-x-1.5 font-mono text-code text-ink">
      {nodes.map((n, i) => (
        <span key={n.id} className="flex items-center gap-1.5" title={n.depends_on?.length ? `after ${n.depends_on.join(", ")}` : undefined}>
          {n.engine}
          {n.provider && <span className="text-faint">({n.provider})</span>}
          {i < nodes.length - 1 && <span className="text-faint">→</span>}
        </span>
      ))}
    </span>
  );
}
