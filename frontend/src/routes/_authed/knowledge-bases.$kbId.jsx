import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { ArrowLeft, Layers, MessageSquarePlus, Settings2, Trash2 } from "lucide-react";
import PageHeader from "@/components/PageHeader";
import DocumentUploader from "@/components/knowledge/DocumentUploader";
import DocumentList from "@/components/knowledge/DocumentList";
import ChunkExplorer from "@/components/knowledge/ChunkExplorer";
import ChunkingComparison from "@/components/knowledge/ChunkingComparison";
import KbSettings from "@/components/knowledge/KbSettings";
import { Button } from "@/components/ui/button";
import { Chip, StatusPill } from "@/components/kf/Primitives";
import { useDeleteKnowledgeBase, useDocuments, useKnowledgeBase } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { isNotFound } from "@/lib/api/adapters";
import { CHUNKING_OPTIONS, EMBEDDING_OPTIONS, labelFor } from "@/lib/ragConfig";

export const Route = createFileRoute("/_authed/knowledge-bases/$kbId")({
  component: KnowledgeBaseDetail,
  validateSearch: (search) => ({ tab: search.tab }),
});

const TABS = [
  { id: "documents", label: "Documents" },
  { id: "chunks", label: "Chunks" },
  { id: "settings", label: "Settings" },
];

function KnowledgeBaseDetail() {
  const { kbId } = Route.useParams();
  const { tab = "documents" } = Route.useSearch();
  const navigate = useNavigate();
  const kbQuery = useKnowledgeBase(kbId);
  const docsQuery = useDocuments(kbId);
  const deleteMutation = useDeleteKnowledgeBase();

  if (kbQuery.isPending) {
    return <div className="h-40 animate-pulse rounded-xl border border-border bg-muted/40" />;
  }
  if (kbQuery.isError && isNotFound(kbQuery.error)) {
    return <p className="text-[13px] text-muted-foreground">This knowledge base no longer exists.</p>;
  }
  if (kbQuery.isError || !kbQuery.data) {
    return (
      <p className="text-[13px] text-destructive">
        Could not load this knowledge base: {errorMessage(kbQuery.error)}{" "}
        <button type="button" className="font-medium underline" onClick={() => kbQuery.refetch()}>
          Try again
        </button>
      </p>
    );
  }

  const kb = kbQuery.data;
  const documents = docsQuery.data ?? [];

  const remove = async () => {
    if (!window.confirm(`Delete "${kb.name}" with all its documents and chunks?`)) return;
    await deleteMutation.mutateAsync(kbId);
    navigate({ to: "/knowledge-bases" });
  };

  return (
    <div>
      <Link to="/knowledge-bases" className="mb-4 inline-flex items-center gap-1 text-[11.5px] text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-3 w-3" /> All knowledge bases
      </Link>

      <PageHeader
        eyebrow={`Knowledge base · ${kb.chunk_count || 0} chunks`}
        title={kb.name}
        description={kb.description || "No description yet."}
        actions={
          <>
            <Button asChild size="sm" variant="outline">
              <Link to="/assistant">
                <MessageSquarePlus className="mr-1.5 h-3.5 w-3.5" /> Ask questions
              </Link>
            </Button>
            <Button size="sm" variant="ghost" onClick={remove} disabled={deleteMutation.isPending} title="Delete knowledge base">
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          </>
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-1.5">
        <StatusPill status={kb.status} />
        <Chip>{labelFor(CHUNKING_OPTIONS, kb.chunking_strategy)}</Chip>
        <Chip>
          {kb.chunk_size} / {kb.chunk_overlap}
        </Chip>
        <Chip>{labelFor(EMBEDDING_OPTIONS, kb.embedding_model)}</Chip>
        <Chip>{kb.document_count || 0} documents</Chip>
        {kb.embedding_target ? <Chip tone="warning">re-embedding with {kb.embedding_target}…</Chip> : null}
      </div>

      <div className="mb-4 flex gap-1 border-b border-border">
        {TABS.map((item) => (
          <Link
            key={item.id}
            to="/knowledge-bases/$kbId"
            params={{ kbId }}
            search={{ tab: item.id }}
            className={`-mb-px border-b-2 px-3 py-2 text-[12.5px] font-medium transition ${
              tab === item.id
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {item.label}
          </Link>
        ))}
      </div>

      {tab === "documents" ? (
        <div className="space-y-3">
          <DocumentUploader kbId={kb.id} />
          {docsQuery.isError && !docsQuery.data ? (
            <p className="text-[12px] text-destructive">Could not load documents: {errorMessage(docsQuery.error)}</p>
          ) : (
            <DocumentList documents={documents} kb={kb} loading={docsQuery.isPending} />
          )}
        </div>
      ) : null}

      {tab === "chunks" ? (
        <div className="space-y-3">
          <ChunkingComparison documents={documents} kb={kb} />
          <ChunkExplorer kbId={kb.id} documents={documents} />
        </div>
      ) : null}

      {tab === "settings" ? (
        <div className="space-y-3">
          <KbSettings kb={kb} />
          <div className="rounded-lg border border-border bg-muted/30 p-3 text-[11.5px] leading-relaxed text-muted-foreground">
            <span className="inline-flex items-center gap-1 font-medium text-foreground">
              <Settings2 className="h-3.5 w-3.5" /> Tip
            </span>{" "}
            To compare two chunking strategies properly, create a second knowledge base with the other strategy and run
            the same evaluation dataset against both. Pipeline Studio can also re-chunk on the fly for a single query.
          </div>
        </div>
      ) : null}
    </div>
  );
}