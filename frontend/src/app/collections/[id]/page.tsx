"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowLeft, FolderMinus, Link2, Pencil, Plus, Trash2, Upload } from "lucide-react";
import { api, ApiError, errorMessage, isUnavailable } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { formatBytes, formatDate, plural } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions, DialogContent } from "@/components/ui/dialog";
import { Checkbox, Input } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Notice, Page, PageHeader, Pager, Table, Td, Th, Tr, Unavailable } from "@/components/ui/misc";
import { DocIcon } from "@/components/doc-icon";
import { UploadDropzone } from "@/components/upload-dropzone";
import { CollectionFormDialog } from "@/components/collection-dialogs";
import { ImportUrlDialog } from "@/components/import-url-dialog";

const PAGE = 50;

export default function CollectionPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const col = useApi(() => api.getCollection(id), [id]);
  const [offset, setOffset] = useState(0);
  const docs = useApi(() => api.collectionDocuments(id, PAGE, offset), [id, offset]);
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [upload, setUpload] = useState(false);
  const [urlOpen, setUrlOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const refresh = () => {
    docs.reload();
    col.reload();
  };

  const back = (
    <Link href="/collections" className="inline-flex items-center gap-1 text-small text-muted hover:text-ink">
      <ArrowLeft className="h-4 w-4" /> Collections
    </Link>
  );

  if (col.error) {
    const missing = col.error instanceof ApiError && col.error.status === 404 && !isUnavailable(col.error);
    return (
      <Page>
        <PageHeader title="Collection" back={back} />
        <Panel>{isUnavailable(col.error) ? <Unavailable /> : missing ? <EmptyState title="Collection not found" /> : <ErrorBanner error={col.error} className="m-4" />}</Panel>
      </Page>
    );
  }

  const removeDoc = async (docId: string, name: string) => {
    setError(null);
    try {
      await api.removeFromCollection(id, docId);
      setNotice(`Removed ${name} from the collection. The document itself is kept.`);
      refresh();
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  const deleteCollection = async () => {
    if (!confirm(`Delete the collection “${col.data?.name}”? Its documents are kept.`)) return;
    try {
      await api.deleteCollection(id);
      router.push("/collections");
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  const items = docs.data?.items ?? [];

  return (
    <Page>
      <PageHeader
        back={back}
        title={col.data?.name ?? "Collection"}
        description={col.data ? col.data.description || `${plural(col.data.document_count, "document")}` : undefined}
        actions={
          <>
            <Button variant="ghost" size="icon" title="Edit" aria-label="Edit collection" onClick={() => setEditing(true)} disabled={!col.data}>
              <Pencil />
            </Button>
            <Button variant="danger-ghost" size="icon" title="Delete collection" aria-label="Delete collection" onClick={deleteCollection} disabled={!col.data}>
              <Trash2 />
            </Button>
            <Button onClick={() => setUrlOpen(true)}>
              <Link2 /> Import from URL
            </Button>
            <Button onClick={() => setAdding(true)}>
              <Plus /> Add documents
            </Button>
            <Button variant="primary" onClick={() => setUpload((u) => !u)}>
              <Upload /> Upload
            </Button>
          </>
        }
      />

      {upload && (
        <Panel className="mb-6 p-4">
          <UploadDropzone collectionId={id} onUploaded={refresh} />
        </Panel>
      )}

      <ErrorBanner error={error ?? docs.error} className="mb-3" />
      <Notice className="mb-3">{notice}</Notice>

      <Panel className="overflow-hidden">
        {docs.loading ? (
          <Loading />
        ) : !items.length ? (
          <EmptyState title="This collection is empty" description="Upload files into it, import from a URL or connection, or add stored documents." />
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Name</Th>
                  <Th>Kind</Th>
                  <Th className="text-right">Pages</Th>
                  <Th className="text-right">Size</Th>
                  <Th>Stored</Th>
                  <Th className="w-0" />
                </tr>
              </thead>
              <tbody>
                {items.map((d) => (
                  <Tr key={d.id}>
                    <Td className="max-w-[28rem]">
                      <Link href={`/documents/${d.id}`} className="flex items-center gap-2.5">
                        <DocIcon kind={d.kind} />
                        <span className="min-w-0 truncate font-medium hover:underline hover:underline-offset-2">{d.filename}</span>
                      </Link>
                    </Td>
                    <Td className="text-small text-muted">{d.kind}</Td>
                    <Td className="text-right">
                      <Mono>{d.page_count ?? "—"}</Mono>
                    </Td>
                    <Td className="text-right">
                      <Mono>{formatBytes(d.size_bytes)}</Mono>
                    </Td>
                    <Td className="text-small whitespace-nowrap text-muted">{formatDate(d.created_at)}</Td>
                    <Td>
                      <Button size="sm" variant="ghost" onClick={() => removeDoc(d.id, d.filename)} title="Remove from collection">
                        <FolderMinus /> Remove
                      </Button>
                    </Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
            <Pager offset={offset} limit={PAGE} total={docs.data?.total ?? 0} onChange={setOffset} />
          </>
        )}
      </Panel>

      <CollectionFormDialog
        open={editing}
        onOpenChange={setEditing}
        collection={col.data}
        onSaved={() => {
          setEditing(false);
          col.reload();
        }}
      />
      <AddDocumentsDialog
        open={adding}
        onOpenChange={setAdding}
        collectionId={id}
        existing={new Set(items.map((d) => d.id))}
        onAdded={(n) => {
          setAdding(false);
          setNotice(n);
          refresh();
        }}
      />
      <ImportUrlDialog open={urlOpen} onOpenChange={setUrlOpen} collectionId={id} onImported={refresh} />
    </Page>
  );
}

function AddDocumentsDialog({
  open,
  onOpenChange,
  collectionId,
  existing,
  onAdded,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  collectionId: string;
  existing: Set<string>;
  onAdded: (notice: string) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {open && (
        <DialogContent title="Add documents" description="Choose stored documents to add to this collection." className="max-w-xl">
          <AddDocumentsForm collectionId={collectionId} existing={existing} onAdded={onAdded} onCancel={() => onOpenChange(false)} />
        </DialogContent>
      )}
    </Dialog>
  );
}

function AddDocumentsForm({
  collectionId,
  existing,
  onAdded,
  onCancel,
}: {
  collectionId: string;
  existing: Set<string>;
  onAdded: (n: string) => void;
  onCancel: () => void;
}) {
  const docs = useApi(() => api.listDocuments(500, 0), []);
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const list = (docs.data?.items ?? []).filter((d) => !q || d.filename.toLowerCase().includes(q.toLowerCase()));

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.addToCollection(collectionId, [...picked]);
      const added = Array.isArray(r?.added) ? r.added.length : (r?.added ?? picked.size);
      const already = Array.isArray(r?.already_present) ? r.already_present.length : (r?.already_present ?? 0);
      onAdded(`Added ${plural(Number(added), "document")}${already ? `, ${already} already in the collection` : ""}.`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3">
      <Input placeholder="Filter by name" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
      <div className="max-h-80 overflow-y-auto rounded-md border border-line">
        {docs.loading ? (
          <Loading className="py-6" />
        ) : !list.length ? (
          <p className="p-3 text-small text-muted">No matching documents.</p>
        ) : (
          list.map((d) => {
            const inCol = existing.has(d.id);
            return (
              <label key={d.id} className="flex h-9 cursor-pointer items-center gap-2.5 border-b border-line px-3 text-sm last:border-0 hover:bg-fill">
                <Checkbox
                  checked={inCol || picked.has(d.id)}
                  disabled={inCol}
                  onChange={() =>
                    setPicked((prev) => {
                      const n = new Set(prev);
                      if (n.has(d.id)) n.delete(d.id);
                      else n.add(d.id);
                      return n;
                    })
                  }
                />
                <DocIcon kind={d.kind} />
                <span className="min-w-0 flex-1 truncate">{d.filename}</span>
                {inCol && <span className="text-xs text-faint">In collection</span>}
              </label>
            );
          })
        )}
      </div>
      <ErrorBanner error={error} />
      <DialogActions>
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button variant="primary" onClick={submit} disabled={busy || !picked.size}>
          {busy ? "Adding" : picked.size ? `Add ${plural(picked.size, "document")}` : "Add documents"}
        </Button>
      </DialogActions>
    </div>
  );
}
