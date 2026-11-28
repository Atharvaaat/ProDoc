"use client";

import Link from "next/link";
import { useState } from "react";
import { FileText, FolderPlus, Link2, Trash2, Upload } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { formatBytes, formatDate, plural } from "@/lib/utils";
import { Chip } from "@/components/ui/chip";
import { Button } from "@/components/ui/button";
import { Checkbox, Select } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Notice, Page, PageHeader, Pager, Table, Td, Th, Tr } from "@/components/ui/misc";
import { UploadDropzone } from "@/components/upload-dropzone";
import { DocIcon } from "@/components/doc-icon";
import { AddToCollectionDialog } from "@/components/collection-dialogs";
import { ImportUrlDialog } from "@/components/import-url-dialog";

const PAGE = 50;

export default function DocumentsPage() {
  const [offset, setOffset] = useState(0);
  const [collectionId, setCollectionId] = useState("");
  const [showUpload, setShowUpload] = useState(false);
  const [showUrl, setShowUrl] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const docs = useApi(() => api.listDocuments(PAGE, offset, { collection_id: collectionId || undefined }), [offset, collectionId]);
  const cols = useApi(() => api.listCollections(), []);

  const items = docs.data?.items ?? [];
  const total = docs.data?.total ?? 0;
  const allOn = items.length > 0 && items.every((d) => selected.has(d.id));

  const toggle = (id: string) =>
    setSelected((prev) => {
      const n = new Set(prev);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const remove = async (ids: string[]) => {
    const label = ids.length === 1 ? `“${items.find((d) => d.id === ids[0])?.filename ?? ids[0]}”` : plural(ids.length, "document");
    if (!confirm(`Delete ${label} and all derived artifacts?`)) return;
    setActionError(null);
    try {
      for (const id of ids) await api.deleteDocument(id);
      setSelected(new Set());
      docs.reload();
    } catch (e) {
      setActionError(errorMessage(e));
      docs.reload();
    }
  };

  return (
    <Page>
      <PageHeader
        title="Documents"
        description="Everything stored in this workspace. Open a document to view pages and run engines on it."
        actions={
          <>
            <Button onClick={() => setShowUrl(true)}>
              <Link2 /> Import from URL
            </Button>
            <Button variant="primary" onClick={() => setShowUpload((s) => !s)}>
              <Upload /> Upload
            </Button>
          </>
        }
      />

      {showUpload && (
        <Panel className="mb-6 p-4">
          <UploadDropzone
            collectionId={collectionId || undefined}
            onUploaded={() => {
              docs.reload();
              cols.reload();
            }}
          />
        </Panel>
      )}

      <div className="mb-3 flex min-h-8 flex-wrap items-center gap-3">
        {!cols.error && (
          <Select
            aria-label="Filter by collection"
            className="h-8 w-56 text-small"
            value={collectionId}
            onChange={(e) => {
              setCollectionId(e.target.value);
              setOffset(0);
              setSelected(new Set());
            }}
          >
            <option value="">All documents</option>
            {cols.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.document_count})
              </option>
            ))}
          </Select>
        )}
        {selected.size > 0 ? (
          <div className="flex items-center gap-2">
            <span className="text-small text-ink tabular-nums">{selected.size} selected</span>
            {!cols.error && (
              <Button size="sm" onClick={() => setAddOpen(true)}>
                <FolderPlus /> Add to collection
              </Button>
            )}
            <Button size="sm" variant="danger-ghost" onClick={() => remove([...selected])}>
              <Trash2 /> Delete
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
              Clear
            </Button>
          </div>
        ) : (
          <span className="text-small text-muted tabular-nums">{docs.data ? plural(total, "document") : ""}</span>
        )}
      </div>

      <ErrorBanner error={docs.error ?? actionError} className="mb-3" />
      <Notice className="mb-3">{notice}</Notice>

      <Panel className="overflow-hidden">
        {docs.loading ? (
          <Loading />
        ) : !items.length ? (
          <EmptyState
            icon={<FileText />}
            title={collectionId ? "No documents in this collection" : "No documents yet"}
            description="Upload PDFs, images, office files, books or media to get started."
            action={
              <Button variant="primary" onClick={() => setShowUpload(true)}>
                Upload documents
              </Button>
            }
          />
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th className="w-0 !pr-0">
                    <Checkbox
                      aria-label="Select all on this page"
                      checked={allOn}
                      onChange={() => setSelected(allOn ? new Set() : new Set(items.map((d) => d.id)))}
                    />
                  </Th>
                  <Th>Name</Th>
                  <Th>Kind</Th>
                  <Th>Type</Th>
                  <Th className="text-right">Pages</Th>
                  <Th className="text-right">Size</Th>
                  <Th>Stored</Th>
                  <Th className="w-0" />
                </tr>
              </thead>
              <tbody>
                {items.map((d) => (
                  <Tr key={d.id} selected={selected.has(d.id)}>
                    <Td className="!pr-0">
                      <Checkbox aria-label={`Select ${d.filename}`} checked={selected.has(d.id)} onChange={() => toggle(d.id)} />
                    </Td>
                    <Td className="max-w-[28rem]">
                      <Link href={`/documents/${d.id}`} className="flex items-center gap-2.5">
                        <DocIcon kind={d.kind} />
                        <span className="min-w-0 truncate font-medium text-ink hover:underline hover:underline-offset-2">{d.filename}</span>
                      </Link>
                    </Td>
                    <Td className="text-small text-muted">{d.kind}</Td>
                    <Td>{d.doc_type ? <Chip>{d.doc_type.replace(/_/g, " ")}</Chip> : <span className="text-faint">—</span>}</Td>
                    <Td className="text-right">
                      <Mono>{d.page_count ?? "—"}</Mono>
                    </Td>
                    <Td className="text-right">
                      <Mono>{formatBytes(d.size_bytes)}</Mono>
                    </Td>
                    <Td className="text-small whitespace-nowrap text-muted">{formatDate(d.created_at)}</Td>
                    <Td>
                      <Button variant="ghost" size="icon-sm" title="Delete" aria-label={`Delete ${d.filename}`} onClick={() => remove([d.id])}>
                        <Trash2 className="text-faint" />
                      </Button>
                    </Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
            <Pager offset={offset} limit={PAGE} total={total} onChange={setOffset} />
          </>
        )}
      </Panel>

      <AddToCollectionDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        documentIds={[...selected]}
        onDone={(c) => {
          setAddOpen(false);
          setNotice(`Added ${plural(selected.size, "document")} to ${c.name}.`);
          setSelected(new Set());
          cols.reload();
        }}
      />
      <ImportUrlDialog
        open={showUrl}
        onOpenChange={setShowUrl}
        onImported={() => {
          docs.reload();
          cols.reload();
        }}
      />
    </Page>
  );
}
