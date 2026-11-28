"use client";

import { useState } from "react";
import { ListChecks, RefreshCw } from "lucide-react";
import { api, isActive } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Button, Segmented, SegmentedButton } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/form";
import { Panel } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Page, PageHeader } from "@/components/ui/misc";
import { JobsTable } from "@/components/jobs-table";

const STATUSES = [
  ["", "All"],
  ["pending", "Pending"],
  ["running", "Running"],
  ["completed", "Completed"],
  ["failed", "Failed"],
] as const;

export default function JobsPage() {
  const [status, setStatus] = useState<string>("");
  const [auto, setAuto] = useState(true);
  const jobs = useApi(
    () => api.listJobs({ status: status || undefined, limit: 200 }),
    [status, auto],
    (d) => (!auto ? 0 : d?.items.some((j) => isActive(j.status)) ? 2000 : 5000),
  );
  const engines = useApi(() => api.listEngines(), []);
  const docs = useApi(() => api.listDocuments(500, 0), []);

  return (
    <Page wide>
      <PageHeader
        title="Jobs"
        description="Every engine run in this workspace, with queue time, run time, errors and retries."
        actions={
          <>
            <label className="mr-2 flex items-center gap-2 text-small text-muted">
              <Checkbox checked={auto} onChange={(e) => setAuto(e.target.checked)} />
              Auto-refresh
            </label>
            <Button onClick={() => jobs.reload()}>
              <RefreshCw /> Refresh
            </Button>
          </>
        }
      />

      <div className="mb-3 flex items-center gap-3">
        <Segmented>
          {STATUSES.map(([s, label]) => (
            <SegmentedButton key={s || "all"} active={status === s} onClick={() => setStatus(s)}>
              {label}
            </SegmentedButton>
          ))}
        </Segmented>
        {jobs.data && <span className="text-small text-muted tabular-nums">{jobs.data.total} jobs</span>}
      </div>

      <ErrorBanner error={jobs.error} className="mb-3" />

      <Panel className="overflow-hidden">
        {jobs.loading ? (
          <Loading />
        ) : !jobs.data?.items.length ? (
          <EmptyState icon={<ListChecks />} title={status ? `No ${status} jobs` : "No jobs yet"} description="Jobs appear here when an engine or workflow runs on a document." />
        ) : (
          <JobsTable jobs={jobs.data.items} engines={engines.data} documents={docs.data?.items} onChanged={() => jobs.reload()} />
        )}
      </Panel>
    </Page>
  );
}
