"use client";

import Link from "next/link";
import { useState } from "react";
import { FolderClosed, Plus } from "lucide-react";
import { api, isUnavailable } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { formatDate } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { EmptyState, ErrorBanner, Loading, Mono, Page, PageHeader, Table, Td, Th, Tr, Unavailable } from "@/components/ui/misc";
import { CollectionFormDialog } from "@/components/collection-dialogs";
import { useRouter } from "next/navigation";

export default function CollectionsPage() {
  const router = useRouter();
  const cols = useApi(() => api.listCollections(), []);
  const [creating, setCreating] = useState(false);
  const unavailable = cols.error && isUnavailable(cols.error);

  return (
    <Page>
      <PageHeader
        title="Collections"
        description="Named groups of documents. A document can belong to several collections."
        actions={
          !unavailable && (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Plus /> New collection
            </Button>
          )
        }
      />
      {!unavailable && <ErrorBanner error={cols.error} className="mb-4" />}
      <Panel className="overflow-hidden">
        {unavailable ? (
          <Unavailable />
        ) : cols.loading ? (
          <Loading />
        ) : !cols.data?.length ? (
          <EmptyState
            icon={<FolderClosed />}
            title="No collections yet"
            description="Create one here, or select documents on the Documents page and add them to a collection."
            action={
              <Button variant="primary" onClick={() => setCreating(true)}>
                New collection
              </Button>
            }
          />
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Name</Th>
                <Th>Description</Th>
                <Th className="text-right">Documents</Th>
                <Th>Updated</Th>
              </tr>
            </thead>
            <tbody>
              {cols.data.map((c) => (
                <Tr key={c.id} className="cursor-pointer" onClick={() => router.push(`/collections/${c.id}`)}>
                  <Td>
                    <Link href={`/collections/${c.id}`} className="flex items-center gap-2.5 font-medium hover:underline hover:underline-offset-2">
                      {c.color ? <span className="h-2.5 w-2.5 shrink-0 rounded-[2px]" style={{ background: c.color }} /> : <FolderClosed className="h-4 w-4 text-faint" strokeWidth={1.75} />}
                      {c.name}
                    </Link>
                  </Td>
                  <Td className="max-w-[28rem] truncate text-small text-muted">{c.description || "—"}</Td>
                  <Td className="text-right">
                    <Mono>{c.document_count}</Mono>
                  </Td>
                  <Td className="text-small whitespace-nowrap text-muted">{formatDate(c.updated_at)}</Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        )}
      </Panel>
      <CollectionFormDialog
        open={creating}
        onOpenChange={setCreating}
        onSaved={(c) => {
          setCreating(false);
          router.push(`/collections/${c.id}`);
        }}
      />
    </Page>
  );
}
