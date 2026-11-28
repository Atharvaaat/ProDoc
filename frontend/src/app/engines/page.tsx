"use client";

import { Boxes, Check, Minus } from "lucide-react";
import { api, type ProviderInfo } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { humanize } from "@/lib/utils";
import { Chip } from "@/components/ui/chip";
import { Panel } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Page, PageHeader } from "@/components/ui/misc";
import { SchemaHint } from "@/components/schema-view";

export default function EnginesPage() {
  const engines = useApi(() => api.listEngines(), []);

  return (
    <Page>
      <PageHeader title="Engines" description="Independent processing engines, what they accept and produce, and the providers behind them." />
      <ErrorBanner error={engines.error} className="mb-4" />
      {engines.loading ? (
        <Loading />
      ) : !engines.data?.length ? (
        <Panel>
          <EmptyState icon={<Boxes />} title="No engines registered" />
        </Panel>
      ) : (
        <Panel className="divide-y divide-line">
          {engines.data.map((e) => (
            <section key={e.engine_id} className="grid gap-6 px-5 py-5 lg:grid-cols-[minmax(0,17rem)_minmax(0,1fr)_minmax(0,19rem)]">
              <div className="min-w-0">
                <div className="flex items-baseline gap-2">
                  <h2 className="text-section text-ink">{e.name}</h2>
                  <Mono className="text-faint">v{e.version}</Mono>
                </div>
                <Mono className="text-muted">{e.engine_id}</Mono>
                {e.description && <p className="mt-2 text-small text-muted">{e.description}</p>}
              </div>

              <div className="min-w-0 space-y-3 text-small">
                <div className="grid grid-cols-[5.5rem_minmax(0,1fr)] gap-2">
                  <span className="text-muted">Accepts</span>
                  <span className="flex flex-wrap gap-1">
                    {e.input_types.map((t) => (
                      <Chip key={t} mono>
                        {t}
                      </Chip>
                    ))}
                  </span>
                  <span className="text-muted">Produces</span>
                  <span className="flex flex-wrap gap-1">
                    {e.output_types.map((t) => (
                      <Chip key={t} mono>
                        {t}
                      </Chip>
                    ))}
                  </span>
                  {e.requires.length > 0 && (
                    <>
                      <span className="text-muted">Requires</span>
                      <Mono>{e.requires.join(", ")}</Mono>
                    </>
                  )}
                  {e.capabilities.length > 0 && (
                    <>
                      <span className="text-muted">Can</span>
                      <span className="text-ink">{e.capabilities.map((c) => humanize(c).toLowerCase()).join(", ")}</span>
                    </>
                  )}
                </div>
                <details className="group">
                  <summary className="cursor-pointer text-small text-muted select-none hover:text-ink">
                    {e.configurable ? "Config schema" : "Not configurable"}
                  </summary>
                  {e.configurable && <SchemaHint schema={e.config_schema} className="mt-2" />}
                </details>
              </div>

              <div className="min-w-0">
                <div className="mb-1.5 text-small text-muted">Providers</div>
                {e.providers.length === 0 ? (
                  <p className="text-small text-faint">Built in, no providers.</p>
                ) : (
                  <ProviderList providers={e.providers} defaultProvider={e.default_provider} />
                )}
              </div>
            </section>
          ))}
        </Panel>
      )}
    </Page>
  );
}

function ProviderRow({ p, isDefault }: { p: ProviderInfo; isDefault: boolean }) {
  return (
    <li className="flex items-start gap-2 px-3 py-1.5" title={p.description}>
      {p.available ? <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink" strokeWidth={2.25} /> : <Minus className="mt-0.5 h-3.5 w-3.5 shrink-0 text-faint" />}
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <Mono className={p.available ? "text-ink" : "text-faint"}>{p.name}</Mono>
          {isDefault && <span className="text-xs text-signal">default</span>}
        </div>
        {p.description && <div className="line-clamp-2 text-xs text-muted">{p.description}</div>}
      </div>
    </li>
  );
}

/** Available providers first; the rest folded away. */
function ProviderList({ providers, defaultProvider }: { providers: ProviderInfo[]; defaultProvider: string | null }) {
  const ready = providers.filter((p) => p.available);
  const rest = providers.filter((p) => !p.available);
  return (
    <div className="rounded-md border border-line">
      <ul className="divide-y divide-line">
        {ready.map((p) => (
          <ProviderRow key={p.name} p={p} isDefault={p.name === defaultProvider} />
        ))}
      </ul>
      {rest.length > 0 && (
        <details className={ready.length ? "border-t border-line" : undefined}>
          <summary className="cursor-pointer px-3 py-1.5 text-small text-muted select-none hover:text-ink">
            {rest.length} not installed or needing an integration
          </summary>
          <ul className="divide-y divide-line border-t border-line">
            {rest.map((p) => (
              <ProviderRow key={p.name} p={p} isDefault={p.name === defaultProvider} />
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
