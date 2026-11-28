"use client";

import Link from "next/link";
import { ArrowRight, LayoutTemplate, Workflow as WorkflowIcon } from "lucide-react";
import { api } from "@/lib/api";
import { Pipeline } from "@/components/pipeline";
import { useApi } from "@/lib/hooks";
import { timeAgo } from "@/lib/utils";
import { Panel, PanelHeader } from "@/components/ui/panel";
import { buttonClass } from "@/components/ui/button";
import { EmptyState, ErrorBanner, Loading, Mono, Page, PageHeader } from "@/components/ui/misc";

export default function TemplatesPage() {
  const templates = useApi(() => api.listTemplates(), []);
  const workflows = useApi(() => api.listWorkflows(), []);

  return (
    <Page>
      <PageHeader
        title="Templates"
        description="Ready-made pipelines to start from, and the workflows saved in this workspace."
        actions={
          <Link href="/studio" className={buttonClass("primary")}>
            New workflow
          </Link>
        }
      />

      <ErrorBanner error={templates.error} className="mb-4" />
      <Panel className="mb-8">
        <PanelHeader title="Templates" description="Open one in Studio to adjust providers and settings before saving." />
        {templates.loading ? (
          <Loading />
        ) : !templates.data?.length ? (
          <EmptyState icon={<LayoutTemplate />} title="No templates available" />
        ) : (
          <ul className="divide-y divide-line">
            {templates.data.map((t) => (
              <li key={t.id} className="grid items-center gap-x-6 gap-y-1 px-4 py-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
                <div className="min-w-0">
                  <div className="text-sm font-medium text-ink">{t.name}</div>
                  <div className="text-small text-muted">{t.description}</div>
                </div>
                <div className="min-w-0">
                  <Pipeline def={t.definition} />
                  <Mono className="text-xs text-faint">{t.id}</Mono>
                </div>
                <Link href={`/studio?template=${encodeURIComponent(t.id)}`} className={buttonClass("secondary", "sm")}>
                  Open in Studio <ArrowRight />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <ErrorBanner error={workflows.error} className="mb-4" />
      <Panel>
        <PanelHeader title="Saved workflows" />
        {workflows.loading ? (
          <Loading />
        ) : !workflows.data?.length ? (
          <EmptyState
            icon={<WorkflowIcon />}
            title="No saved workflows"
            action={
              <Link href="/studio" className={buttonClass("secondary")}>
                Open Studio
              </Link>
            }
          />
        ) : (
          <ul className="divide-y divide-line">
            {workflows.data.map((w) => (
              <li key={w.id} className="grid items-center gap-x-6 gap-y-1 px-4 py-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
                <div className="min-w-0">
                  <div className="flex items-baseline gap-2">
                    <span className="text-sm font-medium text-ink">{w.name}</span>
                    <Mono className="text-faint">v{w.version}</Mono>
                  </div>
                  <div className="text-small text-muted">{w.description || `Updated ${timeAgo(w.updated_at)}`}</div>
                </div>
                <Pipeline def={w.definition} />
                <Link href={`/studio?workflow=${w.id}`} className={buttonClass("secondary", "sm")}>
                  Edit <ArrowRight />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </Page>
  );
}
