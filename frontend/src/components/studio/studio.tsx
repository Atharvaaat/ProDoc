"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  addEdge,
  useEdgesState,
  useNodesState,
  useNodesInitialized,
  useReactFlow,
  type Connection,
  type Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { FilePlus2, Play, Save, Trash2 } from "lucide-react";
import {
  api,
  errorMessage,
  isActive,
  type EngineInfo,
  type Execution,
  type Workflow,
  type WorkflowDefinition,
} from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { cn, timeAgo } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Chip, Status } from "@/components/ui/chip";
import { Checkbox, Field, Hint, Input, Label, Select, Textarea } from "@/components/ui/form";
import { EmptyState, ErrorBanner, Mono } from "@/components/ui/misc";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { SchemaHint } from "@/components/schema-view";
import { OcrProviderSelect, useOcrOptions, type OcrOptions } from "@/components/ocr-provider-select";
import { EngineNode, type EngineFlowNode } from "./engine-node";

const nodeTypes = { engine: EngineNode };
const DND_MIME = "application/prodoc-engine";
const LAYOUT_KEY = (wfId: string) => `prodoc.studio.layout.${wfId}`;
const edgeDefaults = {
  markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color: "#8a8f98" },
  style: { strokeWidth: 1.25, stroke: "#8a8f98" },
};

type Positions = Record<string, { x: number; y: number }>;

// ---------------------------------------------------------------------------------------------
// Definition <-> graph conversion
// ---------------------------------------------------------------------------------------------

/** Column = longest dependency chain; rows stack within a column. */
function autoLayout(def: WorkflowDefinition): Positions {
  const depth: Record<string, number> = {};
  const byId = Object.fromEntries(def.nodes.map((n) => [n.id, n]));
  const visit = (id: string, seen: Set<string>): number => {
    if (depth[id] != null) return depth[id];
    if (seen.has(id)) return 0;
    seen.add(id);
    const deps = byId[id]?.depends_on ?? [];
    depth[id] = deps.length ? Math.max(...deps.map((d) => visit(d, seen) + 1)) : 0;
    return depth[id];
  };
  def.nodes.forEach((n) => visit(n.id, new Set()));
  const rows: Record<number, number> = {};
  const pos: Positions = {};
  for (const n of def.nodes) {
    const c = depth[n.id];
    const r = rows[c] ?? 0;
    rows[c] = r + 1;
    pos[n.id] = { x: 60 + c * 260, y: 60 + r * 120 };
  }
  return pos;
}

function toGraph(def: WorkflowDefinition, engines: EngineInfo[] | undefined, positions?: Positions) {
  const auto = autoLayout(def);
  const nodes: EngineFlowNode[] = def.nodes.map((n) => ({
    id: n.id,
    type: "engine",
    position: positions?.[n.id] ?? auto[n.id],
    data: {
      engine: n.engine,
      engineName: engines?.find((e) => e.engine_id === n.engine)?.name ?? n.engine,
      provider: n.provider ?? null,
      config: n.config ?? {},
    },
  }));
  const edges: Edge[] = def.nodes.flatMap((n) =>
    (n.depends_on ?? []).map((d) => ({ id: `${d}->${n.id}`, source: d, target: n.id, ...edgeDefaults })),
  );
  return { nodes, edges };
}

function toDefinition(nodes: EngineFlowNode[], edges: Edge[]): WorkflowDefinition {
  return {
    nodes: nodes.map((n) => ({
      id: n.id,
      engine: n.data.engine,
      provider: n.data.provider || null,
      config: n.data.config ?? {},
      depends_on: edges.filter((e) => e.target === n.id).map((e) => e.source),
    })),
  };
}

function wouldCycle(edges: Edge[], source: string, target: string): boolean {
  // Adding source->target creates a cycle iff target already reaches source.
  const adj: Record<string, string[]> = {};
  edges.forEach((e) => (adj[e.source] ??= []).push(e.target));
  const stack = [target];
  const seen = new Set<string>();
  while (stack.length) {
    const cur = stack.pop()!;
    if (cur === source) return true;
    if (seen.has(cur)) continue;
    seen.add(cur);
    stack.push(...(adj[cur] ?? []));
  }
  return false;
}

function savePositions(wfId: string, nodes: EngineFlowNode[]) {
  try {
    localStorage.setItem(LAYOUT_KEY(wfId), JSON.stringify(Object.fromEntries(nodes.map((n) => [n.id, n.position]))));
  } catch {
    /* storage unavailable */
  }
}

function loadPositions(wfId: string): Positions | undefined {
  try {
    const s = localStorage.getItem(LAYOUT_KEY(wfId));
    return s ? JSON.parse(s) : undefined;
  } catch {
    return undefined;
  }
}

// ---------------------------------------------------------------------------------------------
// Studio
// ---------------------------------------------------------------------------------------------

export function Studio() {
  return (
    <ReactFlowProvider>
      <StudioInner />
    </ReactFlowProvider>
  );
}

function StudioInner() {
  const router = useRouter();
  const search = useSearchParams();
  const { screenToFlowPosition, fitView } = useReactFlow();

  const engines = useApi(() => api.listEngines(), []);
  const templates = useApi(() => api.listTemplates(), []);
  const workflows = useApi(() => api.listWorkflows(), []);
  const docs = useApi(() => api.listDocuments(500, 0), []);
  const ocrOpts = useOcrOptions();

  const [nodes, setNodes, onNodesChange] = useNodesState<EngineFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [name, setName] = useState("Untitled workflow");
  const [description, setDescription] = useState("");
  const [dirty, setDirty] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [sideTab, setSideTab] = useState<"node" | "run">("node");
  const [selectedDocs, setSelectedDocs] = useState<Set<string>>(new Set());
  const [running, setRunning] = useState(false);
  const [selectedExecId, setSelectedExecId] = useState<string | null>(null);
  const [pendingFit, setPendingFit] = useState(0);

  const executions = useApi<Execution[]>(
    () => (workflow ? api.workflowExecutions(workflow.id) : Promise.resolve([])),
    [workflow?.id],
    (d) => (d?.some((x) => isActive(x.status) || x.jobs.some((j) => isActive(j.status))) ? 2000 : 0),
  );

  const sortedExecs = useMemo(
    () => [...(executions.data ?? [])].sort((a, b) => (a.created_at < b.created_at ? 1 : -1)),
    [executions.data],
  );
  const activeExec = sortedExecs.find((x) => x.id === selectedExecId) ?? null;

  // ----- loading a definition onto the canvas -----
  const loadDefinition = useCallback(
    (def: WorkflowDefinition, positions?: Positions) => {
      const g = toGraph(def, engines.data, positions);
      setNodes(g.nodes);
      setEdges(g.edges);
      setSelectedNodeId(null);
      setSelectedExecId(null);
      // Fit once React Flow has measured the new nodes (see effect below).
      setPendingFit((n) => n + 1);
    },
    [engines.data, setNodes, setEdges],
  );

  // fitView must run after node dimensions are known, otherwise the graph is clipped.
  const nodesInitialized = useNodesInitialized();
  const fittedRef = useRef(0);
  useEffect(() => {
    if (!pendingFit || fittedRef.current === pendingFit || !nodesInitialized) return;
    fittedRef.current = pendingFit;
    // Measure-then-fit can race the canvas layout; fit again once things have settled.
    const timers = [0, 150, 450].map((ms) => setTimeout(() => fitView({ padding: 48, maxZoom: 1.1 }), ms));
    return () => timers.forEach(clearTimeout);
  }, [pendingFit, nodesInitialized, fitView]);

  const loadWorkflow = useCallback(
    (w: Workflow) => {
      setWorkflow(w);
      setName(w.name);
      setDescription(w.description ?? "");
      loadDefinition(w.definition, loadPositions(w.id));
      setDirty(false);
    },
    [loadDefinition],
  );

  const loadTemplate = useCallback(
    (templateId: string) => {
      const t = templates.data?.find((x) => x.id === templateId);
      if (!t) return;
      setWorkflow(null);
      setName(t.name);
      setDescription(t.description ?? "");
      loadDefinition(t.definition);
      setDirty(true);
    },
    [templates.data, loadDefinition],
  );

  // Initial load from ?workflow= / ?template= once data is available.
  const initRef = useRef(false);
  useEffect(() => {
    if (initRef.current || !engines.data) return;
    const wfId = search.get("workflow");
    const tplId = search.get("template");
    if (wfId) {
      initRef.current = true;
      api
        .getWorkflow(wfId)
        .then(loadWorkflow)
        .catch((e) => setError(errorMessage(e)));
    } else if (tplId && templates.data) {
      initRef.current = true;
      // Defer to a microtask so the canvas state update isn't synchronous within the effect.
      queueMicrotask(() => loadTemplate(tplId));
    } else if (!tplId) {
      initRef.current = true;
    }
  }, [engines.data, templates.data, search, loadWorkflow, loadTemplate]);

  // Paint execution statuses (and fresh engine names) onto the nodes for display only.
  const viewNodes = useMemo(() => {
    const statusByNode = new Map<string, { status: string; error: string | null }>();
    activeExec?.jobs.forEach((j) => j.node_id && statusByNode.set(j.node_id, { status: j.status, error: j.error }));
    return nodes.map((n) => {
      const s = statusByNode.get(n.id);
      const engineName = engines.data?.find((e) => e.engine_id === n.data.engine)?.name ?? n.data.engine;
      return { ...n, data: { ...n.data, status: s?.status, error: s?.error ?? null, engineName } };
    });
  }, [nodes, activeExec, engines.data]);

  // ----- graph editing -----
  const nextNodeId = (engineId: string) => {
    const base = engineId.replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 60) || "node";
    if (!nodes.some((n) => n.id === base)) return base;
    let i = 2;
    while (nodes.some((n) => n.id === `${base}_${i}`)) i++;
    return `${base}_${i}`;
  };

  const addNode = (engine: EngineInfo, position?: { x: number; y: number }) => {
    const id = nextNodeId(engine.engine_id);
    const pos = position ?? { x: 80 + nodes.length * 40, y: 80 + nodes.length * 30 };
    setNodes((ns) => [
      ...ns.map((n) => ({ ...n, selected: false })),
      {
        id,
        type: "engine",
        position: pos,
        selected: true,
        data: { engine: engine.engine_id, engineName: engine.name, provider: null, config: {} },
      },
    ]);
    setSelectedNodeId(id);
    setSideTab("node");
    setDirty(true);
  };

  const onConnect = useCallback(
    (c: Connection) => {
      if (!c.source || !c.target || c.source === c.target) return;
      setEdges((es) => {
        if (es.some((e) => e.source === c.source && e.target === c.target)) return es;
        if (wouldCycle(es, c.source!, c.target!)) {
          setError("That connection would create a cycle — workflows must be acyclic.");
          return es;
        }
        setError(null);
        return addEdge({ ...c, id: `${c.source}->${c.target}`, ...edgeDefaults }, es);
      });
      setDirty(true);
    },
    [setEdges],
  );

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    const engineId = e.dataTransfer.getData(DND_MIME);
    const engine = engines.data?.find((x) => x.engine_id === engineId);
    if (!engine) return;
    addNode(engine, screenToFlowPosition({ x: e.clientX - 96, y: e.clientY - 24 }));
  };

  const selectedNode = nodes.find((n) => n.id === selectedNodeId) ?? null;
  const selectedEngine = selectedNode ? engines.data?.find((e) => e.engine_id === selectedNode.data.engine) : undefined;

  const updateNodeData = (id: string, patch: Partial<EngineFlowNode["data"]>) => {
    setNodes((ns) => ns.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...patch } } : n)));
    setDirty(true);
  };

  const renameNode = (oldId: string, newId: string): string | null => {
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(newId)) return "Node id must be 1–64 chars: letters, digits, _ or -";
    if (newId !== oldId && nodes.some((n) => n.id === newId)) return "Another node already uses that id";
    if (newId === oldId) return null;
    setNodes((ns) => ns.map((n) => (n.id === oldId ? { ...n, id: newId } : n)));
    setEdges((es) =>
      es.map((e) => {
        const source = e.source === oldId ? newId : e.source;
        const target = e.target === oldId ? newId : e.target;
        return { ...e, source, target, id: `${source}->${target}` };
      }),
    );
    setSelectedNodeId(newId);
    setDirty(true);
    return null;
  };

  const deleteNode = (id: string) => {
    setNodes((ns) => ns.filter((n) => n.id !== id));
    setEdges((es) => es.filter((e) => e.source !== id && e.target !== id));
    setSelectedNodeId(null);
    setDirty(true);
  };

  const newWorkflow = () => {
    setWorkflow(null);
    setName("Untitled workflow");
    setDescription("");
    setNodes([]);
    setEdges([]);
    setSelectedNodeId(null);
    setSelectedExecId(null);
    setDirty(false);
    router.replace("/studio");
  };

  // ----- persistence -----
  const save = async (): Promise<Workflow | null> => {
    setError(null);
    setNotice(null);
    if (!nodes.length) {
      setError("Add at least one engine node before saving.");
      return null;
    }
    setSaving(true);
    try {
      const body = { name: name.trim() || "Untitled workflow", description, definition: toDefinition(nodes, edges) };
      const w = workflow ? await api.updateWorkflow(workflow.id, body) : await api.createWorkflow(body);
      savePositions(w.id, nodes);
      setWorkflow(w);
      setDirty(false);
      setNotice(`Saved “${w.name}” (v${w.version})`);
      workflows.reload();
      if (!workflow) router.replace(`/studio?workflow=${w.id}`);
      return w;
    } catch (e) {
      setError(`Save failed: ${errorMessage(e)}`);
      return null;
    } finally {
      setSaving(false);
    }
  };

  const run = async () => {
    if (!selectedDocs.size) {
      setError("Select at least one document to run against.");
      return;
    }
    let w = workflow;
    if (!w || dirty) w = await save();
    if (!w) return;
    setRunning(true);
    setError(null);
    try {
      const execs = await api.executeWorkflow(w.id, [...selectedDocs]);
      setNotice(`Started ${execs.length} execution${execs.length === 1 ? "" : "s"}`);
      if (execs[0]) setSelectedExecId(execs[0].id);
      executions.reload();
    } catch (e) {
      setError(`Run failed: ${errorMessage(e)}`);
    } finally {
      setRunning(false);
    }
  };

  // Persist node positions locally when dragged on a saved workflow (backend has no layout field).
  const onNodeDragStop = () => {
    if (workflow) savePositions(workflow.id, nodes);
  };

  const docName = (id: string) => docs.data?.items.find((d) => d.id === id)?.filename ?? id;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Top bar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-line bg-ground px-4 py-2.5">
        <Input
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            setDirty(true);
          }}
          className="h-8 w-52 font-medium xl:w-64"
          aria-label="Workflow name"
        />
        {workflow ? <Mono className="text-muted">v{workflow.version}</Mono> : <span className="text-small text-faint">Not saved</span>}
        {dirty && <span className="text-small text-signal">Modified</span>}
        <div className="mx-1 h-5 w-px bg-line" />
        <Select className="h-8 w-40 text-small xl:w-48" value="" onChange={(e) => e.target.value && loadTemplate(e.target.value)} aria-label="Load template">
          <option value="">Load template</option>
          {templates.data?.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </Select>
        <Select
          className="h-8 w-40 text-small xl:w-48"
          value=""
          onChange={(e) => {
            const w = workflows.data?.find((x) => x.id === e.target.value);
            if (w) {
              loadWorkflow(w);
              router.replace(`/studio?workflow=${w.id}`);
            }
          }}
          aria-label="Open saved workflow"
        >
          <option value="">Open saved workflow</option>
          {workflows.data?.map((w) => (
            <option key={w.id} value={w.id}>
              {w.name} (v{w.version})
            </option>
          ))}
        </Select>
        <div className="ml-auto flex items-center gap-2">
          <Button variant="ghost" onClick={newWorkflow}>
            <FilePlus2 /> New
          </Button>
          <Button onClick={save} disabled={saving}>
            <Save /> {saving ? "Saving" : workflow ? "Save" : "Save as new"}
          </Button>
          <Button variant="primary" onClick={() => setSideTab("run")}>
            <Play /> Run
          </Button>
        </div>
      </div>
      {(error || notice || engines.error) && (
        <div className="border-b border-line bg-surface px-4 py-2">
          <ErrorBanner error={error ?? engines.error} />
          {notice && !error && <div className="text-small text-ink">{notice}</div>}
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        {/* Palette */}
        <div className="w-44 shrink-0 overflow-y-auto border-r border-line bg-surface xl:w-56">
          <div className="border-b border-line px-4 py-3">
            <div className="text-section text-ink">Engines</div>
            <p className="text-xs text-muted">Drag onto the canvas or click to add. Connect an output to an input to add a dependency.</p>
          </div>
          <ul className="divide-y divide-line">
            {engines.data?.map((e) => (
              <li
                key={e.engine_id}
                draggable
                onDragStart={(ev) => {
                  ev.dataTransfer.setData(DND_MIME, e.engine_id);
                  ev.dataTransfer.effectAllowed = "move";
                }}
                onClick={() => addNode(e)}
                className="cursor-grab px-4 py-2 hover:bg-fill active:cursor-grabbing"
              >
                <div className="text-[13px] font-semibold text-ink">{e.name}</div>
                <div className="font-mono text-[11.5px] text-faint">{e.engine_id}</div>
              </li>
            ))}
          </ul>
        </div>

        {/* Canvas */}
        <div
          className="relative min-w-0 flex-1 bg-fill"
          onDragOver={(e) => {
            e.preventDefault();
            e.dataTransfer.dropEffect = "move";
          }}
          onDrop={onDrop}
        >
          <ReactFlow<EngineFlowNode, Edge>
            nodes={viewNodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={(c) => {
              onNodesChange(c);
            }}
            onEdgesChange={(c) => {
              onEdgesChange(c);
              setDirty(true);
            }}
            onNodesDelete={(deleted) => {
              if (deleted.some((d) => d.id === selectedNodeId)) setSelectedNodeId(null);
              setDirty(true);
            }}
            onConnect={onConnect}
            onNodeClick={(_, n) => {
              setSelectedNodeId(n.id);
              setSideTab("node");
            }}
            onNodeDragStop={onNodeDragStop}
            onPaneClick={() => setSelectedNodeId(null)}
            fitView
            fitViewOptions={{ padding: 48, maxZoom: 1.1 }}
            proOptions={{ hideAttribution: true }}
            deleteKeyCode={["Backspace", "Delete"]}
          >
            <Background variant={BackgroundVariant.Dots} gap={16} size={1} color="#c4c7cc" />
            <Controls showInteractive={false} />
            <MiniMap className="!hidden xl:!block" pannable zoomable nodeColor="#d6d8dc" nodeStrokeColor="#c4c7cc" maskColor="rgba(233,234,236,0.6)" />
          </ReactFlow>
          {nodes.length === 0 && (
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
              <div className="rounded-md border border-dashed border-line-strong bg-surface px-6 py-5 text-center">
                <div className="text-sm font-medium text-ink">Empty workflow</div>
                <div className="mt-0.5 text-small text-muted">Drag engines from the palette, or load a template.</div>
              </div>
            </div>
          )}
        </div>

        {/* Side panel */}
        <div className="flex w-72 shrink-0 flex-col border-l border-line bg-surface xl:w-80">
          <Tabs value={sideTab} onValueChange={(v) => setSideTab(v as "node" | "run")} className="flex min-h-0 flex-1 flex-col">
            <TabsList>
              <TabsTrigger value="node">Node</TabsTrigger>
              <TabsTrigger value="run">
                Run and executions
                {sortedExecs.some((x) => isActive(x.status)) && <span className="h-1.5 w-1.5 animate-signal-pulse rounded-full bg-signal" />}
              </TabsTrigger>
            </TabsList>
            <div className="min-h-0 flex-1 overflow-y-auto">
              <TabsContent value="node" className="p-4">
                {selectedNode ? (
                  <NodeConfig
                    key={selectedNode.id}
                    nodeId={selectedNode.id}
                    data={selectedNode.data}
                    engine={selectedEngine}
                    ocrOpts={ocrOpts}
                    dependsOn={edges.filter((e) => e.target === selectedNode.id).map((e) => e.source)}
                    onRename={(newId) => renameNode(selectedNode.id, newId)}
                    onChange={(patch) => updateNodeData(selectedNode.id, patch)}
                    onDelete={() => deleteNode(selectedNode.id)}
                  />
                ) : (
                  <div className="space-y-4">
                    <EmptyState title="No node selected" description="Click a node on the canvas to set its provider and config." className="py-6" />
                    <Field label="Description">
                      <Textarea
                        rows={3}
                        mono={false}
                        value={description}
                        onChange={(e) => {
                          setDescription(e.target.value);
                          setDirty(true);
                        }}
                        placeholder="What does this workflow do?"
                      />
                    </Field>
                    <div className="text-small text-muted">
                      {nodes.length} node{nodes.length === 1 ? "" : "s"} · {edges.length} dependenc{edges.length === 1 ? "y" : "ies"}
                    </div>
                  </div>
                )}
              </TabsContent>

              <TabsContent value="run" className="space-y-5 p-4">
                <div>
                  <div className="mb-1.5 flex items-center justify-between">
                    <Label className="mb-0">Documents</Label>
                    <span className="text-xs text-muted tabular-nums">{selectedDocs.size} selected</span>
                  </div>
                  <div className="max-h-56 overflow-y-auto rounded-md border border-line">
                    {!docs.data?.items.length ? (
                      <div className="p-3 text-small text-muted">No documents stored yet.</div>
                    ) : (
                      docs.data.items.map((d) => (
                        <label key={d.id} className="flex cursor-pointer items-center gap-2 border-b border-line px-2.5 py-1.5 text-small last:border-0 hover:bg-fill">
                          <Checkbox
                            checked={selectedDocs.has(d.id)}
                            onChange={() =>
                              setSelectedDocs((prev) => {
                                const n = new Set(prev);
                                if (n.has(d.id)) n.delete(d.id);
                                else n.add(d.id);
                                return n;
                              })
                            }
                          />
                          <span className="truncate">{d.filename}</span>
                        </label>
                      ))
                    )}
                  </div>
                  <Button variant="primary" className="mt-2 w-full justify-center" onClick={run} disabled={running || saving || !selectedDocs.size || !nodes.length}>
                    <Play /> {running ? "Starting" : dirty || !workflow ? "Save and run" : "Run workflow"}
                  </Button>
                </div>

                <div>
                  <Label>Executions</Label>
                  {!workflow ? (
                    <p className="text-small text-muted">Save the workflow to see its executions.</p>
                  ) : !sortedExecs.length ? (
                    <p className="text-small text-muted">No executions yet.</p>
                  ) : (
                    <ul className="divide-y divide-line rounded-md border border-line">
                      {sortedExecs.map((x) => (
                        <li key={x.id}>
                          <button
                            onClick={() => setSelectedExecId(x.id === selectedExecId ? null : x.id)}
                            className={cn("w-full px-2.5 py-2 text-left hover:bg-fill", x.id === selectedExecId && "bg-fill shadow-[inset_2px_0_0_var(--color-signal)]")}
                          >
                            <div className="flex items-center gap-2">
                              <span className="min-w-0 flex-1 truncate text-small font-medium text-ink">{docName(x.document_id)}</span>
                              <Status status={x.status} className="text-xs" />
                            </div>
                            <div className="text-xs text-faint">
                              v{x.workflow_version} · {timeAgo(x.created_at)} · {x.jobs.filter((j) => j.status === "completed").length}/{x.jobs.length} done
                            </div>
                            {x.id === selectedExecId && (
                              <ul className="mt-2 space-y-1 border-t border-line pt-2">
                                {x.jobs.map((j) => (
                                  <li key={j.id} className="flex items-center gap-2">
                                    <Mono className="flex-1 truncate text-xs">{j.node_id ?? j.engine_id}</Mono>
                                    <Status status={j.status} className="text-xs" />
                                  </li>
                                ))}
                                {x.jobs.find((j) => j.error) && <li className="text-xs break-words text-danger">{x.jobs.find((j) => j.error)?.error}</li>}
                              </ul>
                            )}
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                  {activeExec && <Hint>Nodes show this execution&apos;s job status.</Hint>}
                </div>
              </TabsContent>
            </div>
          </Tabs>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------
// Node config panel
// ---------------------------------------------------------------------------------------------

function NodeConfig({
  nodeId,
  data,
  engine,
  ocrOpts,
  dependsOn,
  onRename,
  onChange,
  onDelete,
}: {
  nodeId: string;
  data: EngineFlowNode["data"];
  engine: EngineInfo | undefined;
  ocrOpts: OcrOptions;
  dependsOn: string[];
  onRename: (id: string) => string | null;
  onChange: (patch: Partial<EngineFlowNode["data"]>) => void;
  onDelete: () => void;
}) {
  const [idText, setIdText] = useState(nodeId);
  const [idError, setIdError] = useState<string | null>(null);
  const [configText, setConfigText] = useState(() => JSON.stringify(data.config ?? {}, null, 2));
  const [configError, setConfigError] = useState<string | null>(null);

  const applyConfig = (text: string) => {
    setConfigText(text);
    try {
      const v = text.trim() ? JSON.parse(text) : {};
      if (typeof v !== "object" || v === null || Array.isArray(v)) throw new Error("must be a JSON object");
      setConfigError(null);
      onChange({ config: v });
    } catch (e) {
      setConfigError(errorMessage(e));
    }
  };

  const missingReqs = (engine?.requires ?? []).filter((r) => !dependsOn.length && r);

  return (
    <div className="space-y-4">
      <div>
        <div className="text-section text-ink">{engine?.name ?? data.engine}</div>
        <Mono className="text-faint">{data.engine}</Mono>
        {engine?.description && <p className="mt-1 text-small text-muted">{engine.description}</p>}
      </div>

      <div>
        <Label>Node id</Label>
        <Input
          value={idText}
          onChange={(e) => setIdText(e.target.value)}
          onBlur={() => setIdError(onRename(idText.trim()))}
          onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
          className="h-8 font-mono text-code"
        />
        {idError && <p className="mt-1 text-xs text-danger">{idError}</p>}
      </div>

      {data.engine === "ocr" ? (
        <div>
          <Label>OCR provider</Label>
          <OcrProviderSelect
            className="h-8 text-small"
            value={data.provider ?? ""}
            onChange={(v) => onChange({ provider: v || null })}
            opts={ocrOpts}
            engine={engine}
            allowDefault
          />
          <Hint>
            Config keys: <code>ocr_mode</code> (fallback or force), <code>dpi</code>, <code>language</code>, <code>pages</code>.
          </Hint>
        </div>
      ) : engine && engine.providers.length > 0 && (
        <div>
          <Label>Provider</Label>
          <Select className="h-8 text-small" value={data.provider ?? ""} onChange={(e) => onChange({ provider: e.target.value || null })}>
            <option value="">Default{engine.default_provider ? ` (${engine.default_provider})` : ""}</option>
            {engine.providers.map((p) => (
              <option key={p.name} value={p.name} disabled={!p.available}>
                {p.name}
                {p.available ? "" : " (unavailable)"}
              </option>
            ))}
          </Select>
        </div>
      )}

      {(engine?.configurable ?? true) && (
        <div>
          <Label>Config (JSON)</Label>
          <Textarea rows={8} value={configText} onChange={(e) => applyConfig(e.target.value)} spellCheck={false} />
          {configError && <p className="mt-1 text-xs text-danger">Invalid JSON: {configError}</p>}
          <SchemaHint schema={engine?.config_schema} className="mt-2" />
        </div>
      )}

      <div className="text-small text-muted">
        <div className="flex flex-wrap items-center gap-1">
          Depends on {dependsOn.length ? dependsOn.map((d) => <Chip key={d} mono>{d}</Chip>) : <span className="text-faint">nothing (root node)</span>}
        </div>
        {engine?.requires.length ? (
          <div className={cn("mt-1", missingReqs.length && "text-signal")}>
            Engine requires output from: {engine.requires.join(", ")}
          </div>
        ) : null}
      </div>

      <Button variant="danger-ghost" size="sm" className="w-full justify-center" onClick={onDelete}>
        <Trash2 /> Remove node
      </Button>
    </div>
  );
}
