"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Package, X } from "lucide-react";
import { api, isUnavailable, type Artifact, type ArtifactRow } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { basename, cn, formatBytes, formatDate, humanize } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Input, Select } from "@/components/ui/form";
import { Bars, Facts, Panel, PanelHeader, Readout } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Page, PageHeader, Pager, Table, Td, Th, Tr, Unavailable } from "@/components/ui/misc";
import { ArtifactDownload } from "@/components/workspace/panels";

const PAGE = 50;

function useDebounced<T>(v: T, ms = 300): T {
  const [d, setD] = useState(v);
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms);
    return () => clearTimeout(t);
  }, [v, ms]);
  return d;
}

export default function ArtifactsPage() {
  const usage = useApi(() => api.storageUsage(), []);
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [engine, setEngine] = useState("");
  const [format, setFormat] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<ArtifactRow | null>(null);
  const dq = useDebounced(q);
  const dformat = useDebounced(format);
  const search = useApi(
    () => api.searchArtifacts({ q: dq || undefined, artifact_type: type || undefined, engine_id: engine || undefined, format: dformat || undefined, limit: PAGE, offset }),
    [dq, type, engine, dformat, offset],
  );

  const u = usage.data;
  const unavailable = search.error && isUnavailable(search.error, true);
  const setFilter = (fn: () => void) => {
    fn();
    setOffset(0);
  };

  return (
    <Page wide>
      <PageHeader title="Artifacts" description="Every file the engines produced, with storage use and lineage." />

      {usage.error ? (
        isUnavailable(usage.error, true) ? null : <ErrorBanner error={usage.error} className="mb-4" />
      ) : (
        <Readout
          className="mb-6"
          figures={[
            { label: "Total stored", value: u ? formatBytes(u.total_bytes) : "—" },
            { label: "Originals", value: u ? formatBytes(u.originals_bytes) : "—", hint: u ? `${u.document_count} documents` : undefined },
            { label: "Artifacts", value: u ? formatBytes(u.artifact_bytes ?? u.total_bytes - u.originals_bytes) : "—", hint: u ? `${u.artifact_count} files` : undefined },
          ]}
        />
      )}

      {u && (u.by_artifact_type.length > 0 || u.by_engine.length > 0) && (
        <div className="mb-6 grid gap-6 lg:grid-cols-2">
          <Panel>
            <PanelHeader title="By artifact type" description="Bytes stored, largest first. Click to filter." />
            <div className="p-4">
              <Bars
                rows={[...u.by_artifact_type]
                  .sort((a, b) => b.bytes - a.bytes)
                  .slice(0, 10)
                  .map((r) => ({ key: r.artifact_type ?? "", label: `${humanize(r.artifact_type ?? "unknown")} (${r.count})`, value: r.bytes }))}
                format={formatBytes}
                highlight={type}
                labelWidth="10rem"
                onSelect={(k) => setFilter(() => setType(type === k ? "" : k))}
              />
            </div>
          </Panel>
          <Panel>
            <PanelHeader title="By engine" description="Bytes stored, largest first. Click to filter." />
            <div className="p-4">
              <Bars
                rows={[...u.by_engine]
                  .sort((a, b) => b.bytes - a.bytes)
                  .slice(0, 10)
                  .map((r) => ({ key: r.engine_id ?? "", label: `${r.engine_id ?? "No engine"} (${r.count})`, value: r.bytes }))}
                format={formatBytes}
                highlight={engine}
                labelWidth="10rem"
                onSelect={(k) => k && setFilter(() => setEngine(engine === k ? "" : k))}
              />
            </div>
          </Panel>
        </div>
      )}

      {unavailable ? (
        <Panel>
          <Unavailable what="Artifact search" />
        </Panel>
      ) : (
        <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
          <Panel className="min-w-0 overflow-hidden">
            <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5">
              <Input placeholder="Search paths and file names" value={q} onChange={(e) => setFilter(() => setQ(e.target.value))} className="h-8 w-52 text-small" />
              <Select aria-label="Artifact type" value={type} onChange={(e) => setFilter(() => setType(e.target.value))} className="h-8 w-40 text-small">
                <option value="">All types</option>
                {u?.by_artifact_type.map((r) => (
                  <option key={r.artifact_type} value={r.artifact_type}>
                    {humanize(r.artifact_type ?? "")}
                  </option>
                ))}
              </Select>
              <Select aria-label="Engine" value={engine} onChange={(e) => setFilter(() => setEngine(e.target.value))} className="h-8 w-32 text-small">
                <option value="">All engines</option>
                {u?.by_engine
                  .filter((r) => r.engine_id)
                  .map((r) => (
                    <option key={r.engine_id!} value={r.engine_id!}>
                      {r.engine_id}
                    </option>
                  ))}
              </Select>
              <Input placeholder="Format" value={format} onChange={(e) => setFilter(() => setFormat(e.target.value))} className="h-8 w-20 font-mono text-code" />
              {(q || type || engine || format) && (
                <Button size="sm" variant="ghost" onClick={() => setFilter(() => (setQ(""), setType(""), setEngine(""), setFormat("")))}>
                  Clear
                </Button>
              )}
              <span className="ml-auto text-small text-muted tabular-nums">{search.data ? `${search.data.total} artifacts` : ""}</span>
            </div>
            {search.loading ? (
              <Loading />
            ) : search.error ? (
              <ErrorBanner error={search.error} className="m-3" />
            ) : !search.data?.items.length ? (
              <EmptyState icon={<Package />} title="No artifacts match" />
            ) : (
              <>
                <Table>
                  <thead>
                    <tr>
                      <Th>File</Th>
                      <Th>Document</Th>
                      <Th>Type</Th>
                      <Th>Engine</Th>
                      <Th className="text-right">Size</Th>
                      <Th>Created</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {search.data.items.map((a) => (
                      <Tr key={a.id} selected={selected?.id === a.id} className="cursor-pointer" onClick={(e) => !(e.target as HTMLElement).closest("a,button") && setSelected(a)}>
                        <Td className="max-w-[16rem]">
                          <div className="flex items-center gap-2">
                            <span className="truncate font-medium" title={a.path}>
                              {basename(a.path)}
                            </span>
                            <Chip mono>v{a.version}</Chip>
                          </div>
                        </Td>
                        <Td className="max-w-[14rem]">
                          <Link href={`/documents/${a.document_id}?tab=artifacts`} className="block truncate text-small text-muted hover:text-ink hover:underline">
                            {a.document_filename ?? a.document_id}
                          </Link>
                        </Td>
                        <Td className="text-small whitespace-nowrap text-muted">{humanize(a.artifact_type)}</Td>
                        <Td>
                          <Mono className="text-muted">{a.engine_id ?? "—"}</Mono>
                        </Td>
                        <Td className="text-right">
                          <Mono>{formatBytes(a.size_bytes)}</Mono>
                        </Td>
                        <Td className="text-small whitespace-nowrap text-muted">{formatDate(a.created_at)}</Td>
                      </Tr>
                    ))}
                  </tbody>
                </Table>
                <Pager offset={offset} limit={PAGE} total={search.data.total} onChange={setOffset} />
              </>
            )}
          </Panel>

          <Panel className="xl:sticky xl:top-6">
            {selected ? (
              <Lineage key={selected.id} artifact={selected} onClose={() => setSelected(null)} onSelect={(a) => setSelected(a)} />
            ) : (
              <EmptyState title="Select an artifact" description="Its details and lineage, what it was built from and what was built from it, appear here." />
            )}
          </Panel>
        </div>
      )}
    </Page>
  );
}

function Lineage({ artifact, onClose, onSelect }: { artifact: ArtifactRow; onClose: () => void; onSelect: (a: ArtifactRow) => void }) {
  const deps = useApi(() => api.artifactDependencies(artifact.id), [artifact.id]);
  const [dlError, setDlError] = useState<string | null>(null);
  return (
    <div>
      <div className="flex items-start gap-2 border-b border-line px-4 py-3">
        <div className="min-w-0 flex-1">
          <div className="truncate text-section text-ink">{basename(artifact.path)}</div>
          <Mono className="block truncate text-xs text-faint" title={artifact.path}>
            {artifact.path}
          </Mono>
        </div>
        <Button size="icon-sm" variant="ghost" onClick={onClose} aria-label="Close">
          <X />
        </Button>
      </div>
      <div className="px-4 py-1">
        <Facts
          items={[
            ["Artifact", <Mono key="i">{artifact.id}</Mono>],
            ["Type", humanize(artifact.artifact_type)],
            ["Format", <Mono key="f">{artifact.format}</Mono>],
            ["Engine", <Mono key="e">{artifact.engine_id ? `${artifact.engine_id} ${artifact.engine_version ?? ""}` : "—"}</Mono>],
            ["Version", <Mono key="v">{artifact.version}</Mono>],
            ["Size", <Mono key="s">{formatBytes(artifact.size_bytes)}</Mono>],
            ["Checksum", <Mono key="c" className="text-xs break-all">{artifact.checksum}</Mono>],
            ["Job", artifact.job_id ? <Mono key="j">{artifact.job_id}</Mono> : "—"],
          ]}
        />
      </div>
      <div className="flex gap-2 border-b border-line px-4 pb-3">
        <ArtifactDownload artifact={artifact} label="Download" onError={setDlError} />
      </div>
      <ErrorBanner error={dlError} className="m-3" />
      {deps.loading ? (
        <Loading className="py-6" />
      ) : deps.error ? (
        <ErrorBanner error={deps.error} className="m-3" />
      ) : (
        <>
          <div className={cn("border-b border-line bg-fill px-4 py-1.5 text-small font-medium text-ink")}>Built from</div>
          <LineageList items={deps.data?.depends_on ?? []} dir="up" onSelect={(a) => onSelect({ ...a, document_filename: artifact.document_filename })} />
          <div className="border-y border-line bg-fill px-4 py-1.5 text-small font-medium text-ink">Used by</div>
          <LineageList items={deps.data?.dependents ?? []} dir="down" onSelect={(a) => onSelect({ ...a, document_filename: artifact.document_filename })} />
        </>
      )}
    </div>
  );
}

function LineageList({ items, dir, onSelect }: { items: Artifact[]; dir: "up" | "down"; onSelect: (a: Artifact) => void }) {
  if (!items.length) return <p className="px-4 py-2 text-small text-faint">None</p>;
  return (
    <ul className="divide-y divide-line">
      {items.map((a) => (
        <li key={a.id}>
          <button onClick={() => onSelect(a)} className="flex w-full items-center gap-2 px-4 py-1.5 text-left hover:bg-fill">
            {dir === "up" ? <ArrowUp className="h-3.5 w-3.5 shrink-0 text-faint" /> : <ArrowDown className="h-3.5 w-3.5 shrink-0 text-faint" />}
            <span className="min-w-0 flex-1 truncate text-small text-ink">{basename(a.path)}</span>
            <Mono className="text-xs text-faint">{a.engine_id ?? ""}</Mono>
          </button>
        </li>
      ))}
    </ul>
  );
}
