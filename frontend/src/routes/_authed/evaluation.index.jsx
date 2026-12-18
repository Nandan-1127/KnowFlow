import { createFileRoute, Link } from "@tanstack/react-router";
import { useState } from "react";
import { ArrowRight, FlaskConical, Plus, Trash2 } from "lucide-react";
import PageHeader from "@/components/PageHeader";
import EmptyState from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/kf/Primitives";
import { useCreateDataset, useDatasets, useDeleteDataset, useKnowledgeBases } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { useWorkspace } from "@/lib/WorkspaceContext";

export const Route = createFileRoute("/_authed/evaluation/")({ component: EvaluationPage });

function EvaluationPage() {
  const { workspaceId } = useWorkspace();
  const datasets = useDatasets(workspaceId);
  const bases = useKnowledgeBases(workspaceId);
  const createMutation = useCreateDataset();
  const deleteMutation = useDeleteDataset();

  const [name, setName] = useState("");
  const [kbId, setKbId] = useState("");
  const [formError, setFormError] = useState("");
  const busy = createMutation.isPending;

  const readyBases = (bases.data || []).filter((base) => (base.chunk_count || 0) > 0);

  const create = async () => {
    const target = kbId || readyBases[0]?.id;
    if (!name.trim() || !target || !workspaceId) return;
    setFormError("");
    try {
      await createMutation.mutateAsync({ workspace_id: workspaceId, knowledge_base_id: target, name: name.trim(), description: "", questions: [] });
      setName("");
    } catch (error) {
      setFormError(errorMessage(error, "Could not create the dataset."));
    }
  };

  const remove = (event, dataset) => {
    event.preventDefault();
    event.stopPropagation();
    if (!window.confirm(`Delete "${dataset.name}", its questions and all its runs?`)) return;
    deleteMutation.mutate(dataset.id);
  };

  const labelled = (dataset) =>
    (dataset.questions || []).filter((row) => (row.relevant_documents || []).length || (row.relevant_chunks || []).length).length;

  return (
    <div>
      <PageHeader
        eyebrow="Measurement"
        title="Evaluation Lab"
        description="Build a small labelled question set, run it against a configuration, and read Precision@K, Recall@K, MAP, MRR and NDCG. Same dataset, different config — that is how a change gets proven."
      />

      <div className="grid gap-3 lg:grid-cols-[1.4fr_1fr]">
        <section>
          <div className="mb-2 flex items-center justify-between">
            <h2 className="font-heading text-[13.5px] font-semibold text-foreground">Datasets</h2>
            <span className="font-mono text-[10px] text-muted-foreground">{datasets.data?.length ?? 0} total</span>
          </div>
          {datasets.isPending ? (
            <div className="h-24 animate-pulse rounded-xl border border-border bg-muted/40" />
          ) : datasets.isError ? (
            <p className="rounded-xl border border-dashed border-destructive/40 p-4 text-[11.5px] text-destructive">
              Could not load datasets: {errorMessage(datasets.error)}{" "}
              <button type="button" className="underline" onClick={() => datasets.refetch()}>
                Try again
              </button>
            </p>
          ) : !datasets.data?.length ? (
            <EmptyState
              icon={FlaskConical}
              title="No evaluation dataset"
              description="A dataset is a handful of questions plus the documents (or exact chunks) that answer each one. Three is enough to start."
            />
          ) : (
            <div className="kf-panel divide-y divide-border">
              {datasets.data.map((dataset) => (
                <Link
                  key={dataset.id}
                  to="/evaluation/$datasetId"
                  params={{ datasetId: dataset.id }}
                  className="group flex items-center gap-3 p-3 transition hover:bg-muted/40"
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12.5px] font-medium text-foreground">{dataset.name}</div>
                    <div className="mt-1 flex items-center gap-1.5">
                      <Chip>{(dataset.questions || []).length} questions</Chip>
                      <Chip>{labelled(dataset)} labelled</Chip>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={(event) => remove(event, dataset)}
                    disabled={deleteMutation.isPending}
                    aria-label="Delete dataset"
                    className="text-muted-foreground opacity-0 transition hover:text-destructive group-hover:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                  <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" />
                </Link>
              ))}
            </div>
          )}
        </section>

        <section className="kf-panel h-fit p-4">
          <h2 className="font-heading text-[13.5px] font-semibold text-foreground">New dataset</h2>
          <p className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">
            Tie it to the knowledge base you want to measure.
          </p>
          {!readyBases.length ? (
            <div className="mt-3 rounded-lg border border-dashed border-border p-3">
              <p className="text-[11.5px] text-muted-foreground">
                {bases.isPending ? "Loading…" : bases.isError ? `Could not load knowledge bases: ${errorMessage(bases.error)}` : "Index a knowledge base first — evaluation needs chunks to retrieve."}
              </p>
              <Button asChild size="sm" variant="outline" className="mt-2">
                <Link to="/knowledge-bases">Knowledge bases</Link>
              </Button>
            </div>
          ) : (
            <div className="mt-3 space-y-2">
              <input
                className="kf-input"
                placeholder="Dataset name — e.g. AI & ML midterm questions"
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
              <select className="kf-select" value={kbId || readyBases[0]?.id} onChange={(event) => setKbId(event.target.value)}>
                {readyBases.map((base) => (
                  <option key={base.id} value={base.id}>
                    {base.name} · {base.chunk_count} chunks · {base.embedding_model}
                  </option>
                ))}
              </select>
              <Button size="sm" className="w-full" onClick={create} disabled={busy || !name.trim()}>
                <Plus className="mr-1.5 h-3.5 w-3.5" /> {busy ? "Creating…" : "Create dataset"}
              </Button>
              {formError ? <p className="text-[11.5px] text-destructive">{formError}</p> : null}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}