"use client";

import Link from "next/link";
import { useState } from "react";
import { api, errorMessage, isUnavailable, type Document } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions, DialogContent } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/form";
import { ErrorBanner, Notice } from "@/components/ui/misc";
import { CollectionSelect, TemplateSelect } from "@/components/collection-dialogs";

export function ImportUrlDialog({
  open,
  onOpenChange,
  onImported,
  collectionId,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onImported?: (d: Document) => void;
  collectionId?: string;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {open && (
        <DialogContent title="Import from URL" description="The server downloads the file and stores it like an upload.">
          <ImportUrlForm onImported={onImported} onClose={() => onOpenChange(false)} collectionId={collectionId} />
        </DialogContent>
      )}
    </Dialog>
  );
}

function ImportUrlForm({ onImported, onClose, collectionId }: { onImported?: (d: Document) => void; onClose: () => void; collectionId?: string }) {
  const [url, setUrl] = useState("");
  const [template, setTemplate] = useState("");
  const [collection, setCollection] = useState(collectionId ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Document | null>(null);

  const submit = async () => {
    if (!/^https?:\/\//i.test(url.trim())) return setError("Enter an http(s) URL");
    setBusy(true);
    setError(null);
    try {
      const d = await api.importUrl({ url: url.trim(), template: template || undefined, collection_id: collection || undefined });
      setDone(d);
      setUrl("");
      onImported?.(d);
    } catch (e) {
      setError(isUnavailable(e) ? "Importing from a URL isn't available on this backend yet." : errorMessage(e));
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
      <Field label="URL" htmlFor="imp-url">
        <Input id="imp-url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/report.pdf" autoFocus className="font-mono text-code" />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Run on import" htmlFor="imp-tpl">
          <TemplateSelect id="imp-tpl" value={template} onChange={setTemplate} />
        </Field>
        {!collectionId && (
          <Field label="Collection" htmlFor="imp-col">
            <CollectionSelect id="imp-col" value={collection} onChange={setCollection} />
          </Field>
        )}
      </div>
      <ErrorBanner error={error} />
      {done && (
        <Notice>
          {done.duplicate ? "Already stored as " : "Stored "}
          <Link href={`/documents/${done.id}`} className="font-medium underline underline-offset-2">
            {done.filename}
          </Link>
          {done.execution_id ? ", workflow started." : "."}
        </Notice>
      )}
      <DialogActions>
        <Button variant="ghost" onClick={onClose}>
          Close
        </Button>
        <Button variant="primary" type="submit" disabled={busy}>
          {busy ? "Importing" : "Import"}
        </Button>
      </DialogActions>
    </form>
  );
}
