"use client";

import { memo } from "react";
import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { cn } from "@/lib/utils";
import { Status } from "@/components/ui/chip";

export type EngineNodeData = {
  engine: string;
  engineName: string;
  provider: string | null;
  config: Record<string, unknown>;
  /** Job status from the selected execution, if any. */
  status?: string;
  error?: string | null;
};

export type EngineFlowNode = Node<EngineNodeData, "engine">;

function EngineNodeImpl({ id, data, selected }: NodeProps<EngineFlowNode>) {
  const cfg = Object.keys(data.config ?? {}).length;
  return (
    <div
      className={cn(
        "relative w-52 rounded-md border bg-surface px-3 py-2.5 transition-colors",
        data.status === "running" ? "border-signal" : data.status === "failed" ? "border-danger" : "border-line-strong",
        selected && "outline-2 outline-offset-2 outline-signal",
      )}
      title={data.error ?? undefined}
    >
      <Handle type="target" position={Position.Left} className="!h-2 !w-2 !rounded-[2px] !border !border-ink !bg-surface" />
      <div className="truncate text-[13px] leading-5 font-semibold text-ink">{data.engineName}</div>
      <div className="flex items-center gap-1 font-mono text-[11.5px] leading-4 text-faint">
        <span className="truncate">{data.engine}</span>
        {id !== data.engine && <span className="truncate">· {id}</span>}
      </div>
      {(data.provider || cfg > 0) && (
        <div className="mt-1.5 flex items-center gap-2 border-t border-line pt-1.5 text-xs text-muted">
          {data.provider && <span className="truncate font-mono">{data.provider}</span>}
          {cfg > 0 && <span className="shrink-0">{cfg === 1 ? "1 setting" : `${cfg} settings`}</span>}
        </div>
      )}
      {data.status && (
        <div className="mt-1.5 border-t border-line pt-1.5">
          <Status status={data.status} className="text-xs" />
        </div>
      )}
      <Handle type="source" position={Position.Right} className="!h-2 !w-2 !rounded-[2px] !border !border-ink !bg-ink" />
    </div>
  );
}

export const EngineNode = memo(EngineNodeImpl);
