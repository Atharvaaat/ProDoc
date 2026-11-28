"use client";

import { useState } from "react";
import { api, errorMessage, isUnavailable, type Collection } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { plural } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions, DialogContent } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { ErrorBanner, Unavailable } from "@/components/ui/misc";

/** Create or edit a collection's name + description. */
export function CollectionFormDialog({
  open,
  onOpenChange,
  collection,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  collection?: Collection;
  onSaved: (c: Collection) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {open && (
        <DialogContent title={collection ? "Edit collection" : "New collection"} description="Collections group documents for browsing, imports and batch runs.">
          <CollectionForm key={collection?.id ?? "new"} collection={collection} onSaved={onSaved} onCancel={() => onOpenChange(false)} />
        </DialogContent>
      )}
    </Dialog>
  );
}

function CollectionForm({ collection, onSaved, onCancel }: { collection?: Collection; onSaved: (c: Collection) => void; onCancel: () => void }) {
  const [name, setName] = useState(collection?.name ?? "");
  const [description, setDescription] = useState(collection?.description ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!name.trim()) return setError("Name is required");
    setBusy(true);
    setError(null);
    try {
      // PUT replaces every field, so carry the colour through unchanged.
      const body = { name: name.trim(), description: description.trim(), color: collection?.color ?? null };
      onSaved(collection ? await api.updateCollection(collection.id, body) : await api.createCollection(body));
    } catch (e) {
      setError(isUnavailable(e) ? "Collections aren't available on this backend yet." : errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <Field label="Name" htmlFor="col-name">
        <Input id="col-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Q3 invoices" autoFocus />
      </Field>
      <Field label="Description" htmlFor="col-desc">
        <Textarea id="col-desc" mono={false} rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <ErrorBanner error={error} />
      <DialogActions>
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button variant="primary" type="submit" disabled={busy}>
          {busy ? "Saving" : collection ? "Save changes" : "Create collection"}
        </Button>
      </DialogActions>
    </form>
  );
}

/** Add a set of documents to an existing or new collection. */
export function AddToCollectionDialog({
  open,
  onOpenChange,
  documentIds,
  onDone,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  documentIds: string[];
  onDone: (c: Collection) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {open && (
        <DialogContent title="Add to collection" description={`${plural(documentIds.length, "document")} selected.`}>
          <AddForm documentIds={documentIds} onDone={onDone} onCancel={() => onOpenChange(false)} />
        </DialogContent>
      )}
    </Dialog>
  );
}

function AddForm({ documentIds, onDone, onCancel }: { documentIds: string[]; onDone: (c: Collection) => void; onCancel: () => void }) {
  const cols = useApi(() => api.listCollections(), []);
  const [target, setTarget] = useState<string>("");
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const creating = target === "__new" || (!!cols.data && cols.data.length === 0);

  if (cols.error && isUnavailable(cols.error)) return <Unavailable what="Collections" className="py-6" />;

  const submit = async () => {
    setError(null);
    setBusy(true);
    try {
      let c = cols.data?.find((x) => x.id === target);
      if (creating) {
        if (!newName.trim()) throw new Error("Name the new collection");
        c = await api.createCollection({ name: newName.trim() });
      }
      if (!c) throw new Error("Choose a collection");
      await api.addToCollection(c.id, documentIds);
      onDone(c);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <ErrorBanner error={cols.error} />
      {!!cols.data?.length && (
        <Field label="Collection" htmlFor="add-col">
          <Select id="add-col" value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Choose a collection</option>
            {cols.data.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.document_count})
              </option>
            ))}
            <option value="__new">New collection…</option>
          </Select>
        </Field>
      )}
      {creating && (
        <Field label="New collection name" htmlFor="add-col-new">
          <Input id="add-col-new" value={newName} onChange={(e) => setNewName(e.target.value)} autoFocus />
        </Field>
      )}
      <ErrorBanner error={error} />
      <DialogActions>
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button variant="primary" onClick={submit} disabled={busy || (!creating && !target)}>
          {busy ? "Adding" : "Add documents"}
        </Button>
      </DialogActions>
    </div>
  );
}

/** Pick a collection (or none) — used by import forms. Hidden when collections aren't available. */
export function CollectionSelect({ value, onChange, id, className }: { value: string; onChange: (v: string) => void; id?: string; className?: string }) {
  const cols = useApi(() => api.listCollections(), []);
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)} className={className} disabled={!!cols.error}>
      <option value="">{cols.error ? "Collections unavailable" : "No collection"}</option>
      {cols.data?.map((c) => (
        <option key={c.id} value={c.id}>
          {c.name}
        </option>
      ))}
    </Select>
  );
}

/** Pick a workflow template (or none). */
export function TemplateSelect({ value, onChange, id, className }: { value: string; onChange: (v: string) => void; id?: string; className?: string }) {
  const t = useApi(() => api.listTemplates(), []);
  return (
    <Select id={id} value={value} onChange={(e) => onChange(e.target.value)} className={className}>
      <option value="">Nothing, just store</option>
      {t.data?.map((x) => (
        <option key={x.id} value={x.id}>
          {x.name}
        </option>
      ))}
    </Select>
  );
}
