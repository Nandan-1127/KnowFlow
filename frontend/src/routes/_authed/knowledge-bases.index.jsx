import { createFileRoute, Link } from "@tanstack/react-router";
import { useState } from "react";
import { ArrowRight, Database, Plus } from "lucide-react";
import PageHeader from "@/components/PageHeader";
import EmptyState from "@/components/EmptyState";
import KnowledgeBaseDialog from "@/components/knowledge/KnowledgeBaseDialog";
import { Button } from "@/components/ui/button";
import { Chip, StatusPill } from "@/components/kf/Primitives";
import { useCreateKnowledgeBase, useKnowledgeBases } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { CHUNKING_OPTIONS, EMBEDDING_OPTIONS, labelFor } from "@/lib/ragConfig";
import { useWorkspace } from "@/lib/WorkspaceContext";

export const Route = createFileRoute("/_authed/knowledge-bases/")({ component: KnowledgeBasesPage });

function KnowledgeBasesPage() {
  const { workspaceId } = useWorkspace();
  const [dialogOpen, setDialogOpen] = useState(false);
  const { data: bases, isPending, isError, error, refetch } = useKnowledgeBases(workspaceId);
  const createMutation = useCreateKnowledgeBase();
  const loading = Boolean(workspaceId) && isPending;

  const create = async (values) => {
    await createMutation.mutateAsync({ ...values, workspace_id: workspaceId });
    setDialogOpen(false);
  };

  return (
    <div>
      <PageHeader
        eyebrow="Corpus"
        title="Knowledge Bases"
        description="Each base owns its documents, chunking strategy and embedding model. Upload course notes, lecture PDFs or readings, then inspect exactly how they were split."
        actions={
          <Button size="sm" data-testid="kb-new" onClick={() => setDialogOpen(true)} disabled={!workspaceId}>
            <Plus className="mr-1.5 h-3.5 w-3.5" /> New knowledge base
          </Button>
        }
      />

      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {[0, 1].map((index) => (
            <div key={index} className="h-36 animate-pulse rounded-xl border border-border bg-muted/40" />
          ))}
        </div>
      ) : isError ? (
        <div className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-[12.5px] text-destructive">
          Could not load knowledge bases: {errorMessage(error)}{" "}
          <button type="button" className="font-medium underline" onClick={() => refetch()}>
            Try again
          </button>
        </div>
      ) : !bases?.length ? (
        <EmptyState
          icon={Database}
          title="No knowledge base yet"
          description="Create one, then upload your study notes. A structure-aware base is the best starting point for course material."
          action={
            <Button size="sm" onClick={() => setDialogOpen(true)}>
              <Plus className="mr-1.5 h-3.5 w-3.5" /> Create knowledge base
            </Button>
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {bases.map((base) => (
            <Link
              key={base.id}
              data-testid="kb-card"
              to="/knowledge-bases/$kbId"
              params={{ kbId: base.id }}
              className="kf-panel group p-4 transition hover:border-primary/40 hover:shadow-sm"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h3 className="truncate font-heading text-[14.5px] font-semibold text-foreground">{base.name}</h3>
                  <p className="mt-1 line-clamp-2 text-[11.5px] leading-relaxed text-muted-foreground">
                    {base.description || "No description"}
                  </p>
                </div>
                <StatusPill status={base.status} />
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-1.5">
                <Chip>{labelFor(CHUNKING_OPTIONS, base.chunking_strategy)}</Chip>
                <Chip>{labelFor(EMBEDDING_OPTIONS, base.embedding_model)}</Chip>
                <Chip>{base.chunk_size} / {base.chunk_overlap}</Chip>
                {base.embedding_target ? <Chip tone="warning">re-embedding · {base.embedding_target}</Chip> : null}
              </div>
              <div className="mt-3 flex items-center justify-between border-t border-border pt-2.5">
                <span className="font-mono text-[10.5px] text-muted-foreground">
                  {base.document_count || 0} docs · {base.chunk_count || 0} chunks
                </span>
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-primary opacity-0 transition group-hover:opacity-100">
                  Open <ArrowRight className="h-3 w-3" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}

      <KnowledgeBaseDialog open={dialogOpen} onOpenChange={setDialogOpen} onSubmit={create} />
    </div>
  );
}