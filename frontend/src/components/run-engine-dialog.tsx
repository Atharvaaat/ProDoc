"use client";

import { useState } from "react";
import { Play } from "lucide-react";
import { api, errorMessage, type EngineInfo, type Job } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Dialog, DialogActions, DialogContent } from "@/components/ui/dialog";
import { Field, Select } from "@/components/ui/form";
import { ErrorBanner } from "@/components/ui/misc";
import { useOcrOptions } from "@/components/ocr-provider-select";
import { EngineConfigFields, defaultSpec, finalizeSpec, type RunSpec } from "@/components/engine-forms";

/**
 * Run one engine on one document. With `engines`, the dialog also offers an engine picker
 * (used by the "Run with options" toolbar action).
 */
export function RunEngineDialog({
  engine,
  engines,
  documentId,
  docKind,
  open,
  onOpenChange,
  onStarted,
}: {
  docKind?: string | null;
  engine: EngineInfo | null;
  engines?: EngineInfo[];
  documentId: string;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onStarted: (job: Job) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {open && (engine || engines?.length) && (
        <RunEngineBody
          key={engine?.engine_id ?? "pick"}
          initial={engine ?? engines![0]}
          engines={engines}
          documentId={documentId}
          docKind={docKind}
          onStarted={(j) => {
            onStarted(j);
            onOpenChange(false);
          }}
        />
      )}
    </Dialog>
  );
}

function RunEngineBody({
  initial,
  engines,
  documentId,
  docKind,
  onStarted,
}: {
  docKind?: string | null;
  initial: EngineInfo;
  engines?: EngineInfo[];
  documentId: string;
  onStarted: (j: Job) => void;
}) {
  const [engine, setEngine] = useState(initial);
  const [spec, setSpec] = useState<RunSpec>(() => defaultSpec(initial.engine_id, docKind));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ocrOpts = useOcrOptions();

  const submit = async () => {
    const f = finalizeSpec(engine.engine_id, spec);
    if (typeof f === "string") return setError(f);
    let provider = f.provider;
    if (engine.engine_id === "ocr" && !provider) provider = ocrOpts.integrations?.find((i) => i.is_default && i.enabled)?.id ?? "auto";
    setBusy(true);
    setError(null);
    try {
      onStarted(await api.process(engine.engine_id, { document_id: documentId, provider, config: f.config }));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <DialogContent title={`Run ${engine.name}`} description={engine.description}>
      <div className="space-y-4">
        {engines && engines.length > 1 && (
          <Field label="Engine">
            <Select
              value={engine.engine_id}
              onChange={(e) => {
                const next = engines.find((x) => x.engine_id === e.target.value);
                if (!next) return;
                setEngine(next);
                setSpec(defaultSpec(next.engine_id, docKind));
                setError(null);
              }}
            >
              {engines.map((e) => (
                <option key={e.engine_id} value={e.engine_id}>
                  {e.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <EngineConfigFields engineId={engine.engine_id} engine={engine} spec={spec} onChange={setSpec} ocrOpts={ocrOpts} docKind={docKind} />
        <ErrorBanner error={error} />
      </div>
      <DialogActions>
        <Button variant="primary" onClick={submit} disabled={busy}>
          <Play /> {busy ? "Starting" : "Run"}
        </Button>
      </DialogActions>
    </DialogContent>
  );
}
