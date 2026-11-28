"use client";

import { useParams } from "next/navigation";
import { ModulePage, MODULES } from "@/components/module-page";
import { EmptyState, Page } from "@/components/ui/misc";

export default function ModuleRoute() {
  const { module } = useParams<{ module: string }>();
  const def = MODULES[module];
  if (!def)
    return (
      <Page>
        <EmptyState title="Unknown module" description={`There is no processing module called “${module}”.`} />
      </Page>
    );
  return <ModulePage key={def.id} module={def} />;
}
