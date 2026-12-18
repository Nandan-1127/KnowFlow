import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { FlaskConical, Loader2, Play, Plus, Trash2, Workflow } from "lucide-react";
import PageHeader from "@/components/PageHeader";
import PipelineConfigForm from "@/components/PipelineConfigForm";
import EmptyState from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/kf/Primitives";
import { toExperimentBody, toVariantBody } from "@/lib/api/adapters";
import { useCreateExperiment, useDeleteExperiment, useExperiments, useKnowledgeBases } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { DEFAULT_CONFIG, mergeConfig } from "@/lib/ragConfig";
import { useWorkspace } from "@/lib/WorkspaceContext";
import { formatDate } from "@/lib/format";

export const Route = createFileRoute("/_authed/studio/")({ component: StudioPage });

const LETTERS = ["A", "B", "C", "D"];

const PRESETS = [
  {
    id: "rerank",
    label: "Rerank off vs heuristic",
    hint: "Does the lexical heuristic rerank change the ranking? Pick Cross-encoder on a variant to try the neural one.",
    build: (base) => [
      { ...base, retrieval_method: "hybrid", rerank: "none" },
      { ...base, retrieval_method: "hybrid", rerank: "heuristic-rerank" },
    ],
  },
  {
    id: "retrieval",
    label: "Dense vs hybrid",
    hint: "Semantic recall against keyword blending.",
    build: (base) => [
      { ...base, retrieval_method: "dense", rerank: "none" },
      { ...base, retrieval_method: "hybrid", rerank: "none" },
    ],
  },
  {
    id: "embedding",
    label: "Hashed vs semantic",
    hint: "Baseline token hashing against the semantic projection.",
    build: (base) => [
      { ...base, embedding_model: "hashed-128", rerank: "none" },
      { ...base, embedding_model: "semantic-bge", rerank: "none" },
    ],
  },
  {
    id: "chunking",
    label: "Fixed vs structure",
    hint: "Re-chunks your documents on the fly for this query.",
    build: (base) => [
      { ...base, chunking_strategy: "fixed", rerank: "heuristic-rerank" },
      { ...base, chunking_strategy: "structure", rerank: "heuristic-rerank" },
    ],
  },
];

function StudioPage() {
  const { workspaceId } = useWorkspace();
  const navigate = useNavigate();
  const bases = useKnowledgeBases(workspaceId);
  const experiments = useExperiments(workspaceId);
  const createMutation = useCreateExperiment();
  const deleteMutation = useDeleteExperiment();

  const [kbId, setKbId] = useState("");
  const [query, setQuery] = useState("How does the retrieval retry decide when the evidence is good enough?");
  const [name, setName] = useState("");
  const [variants, setVariants] = useState([]);
  const [error, setError] = useState("");

  const running = createMutation.isPending;
  const readyBases = (bases.data || []).filter((base) => (base.chunk_count || 0) > 0);
  const kb = readyBases.find((base) => base.id === kbId) || readyBases[0] || null;

  useEffect(() => {
    if (!kb) return;
    const base = mergeConfig(DEFAULT_CONFIG, {
      chunking_strategy: kb.chunking_strategy,
      chunk_size: kb.chunk_size,
      chunk_overlap: kb.chunk_overlap,
      embedding_model: kb.embedding_model,
    });
    setKbId(kb.id);
    setVariants([
      { ...base, retrieval_method: "dense", rerank: "none" },
      { ...base, retrieval_method: "hybrid", rerank: "heuristic-rerank" },
    ]);
  }, [kb?.id]);

  const updateVariant = (index, next) =>
    setVariants((previous) => previous.map((variant, i) => (i === index ? next : variant)));

  const checkVariants = () => {
    if (variants.length < 2 || variants.length > 4) return "An experiment needs 2 to 4 variants.";
    for (const [index, variant] of variants.entries()) {
      if (variant.chunk_size && variant.chunk_overlap != null && variant.chunk_overlap >= variant.chunk_size) {
        return `Variant ${LETTERS[index]}: the overlap must be smaller than the chunk size.`;
      }
    }
    return "";
  };

  const run = async () => {
    if (!kb || !query.trim()) return;
    const problem = checkVariants();
    if (problem) {
      setError(problem);
      return;
    }
    setError("");
    try {
      const experiment = await createMutation.mutateAsync(
        toExperimentBody({
          workspaceId,
          kbId: kb.id,
          name: name.trim() || undefined,
          query: query.trim(),
          configs: variants.map(toVariantBody),
        })
      );
      navigate({ to: "/studio/$experimentId", params: { experimentId: experiment.id } });
    } catch (runError) {
      setError(errorMessage(runError, "The experiment could not be started."));
    }
  };

  const remove = (event, experiment) => {
    event.preventDefault();
    event.stopPropagation();
    if (!window.confirm(`Delete "${experiment.name || "this experiment"}"? Its trace stays in Observability.`)) return;
    deleteMutation.mutate(experiment.id);
  };

  return (
    <div>
      <PageHeader
        eyebrow="Experiment"
        title="Pipeline Studio"
        description="Change one variable, keep the question fixed, and compare the rankings side by side. Every variant runs the same retrieval pipeline over the same question, so differences come from the settings you change. Rerank here is a lexical heuristic, not a neural model."
      />

      {!readyBases.length ? (
        <EmptyState
          icon={FlaskConical}
          title="Index a document first"
          description="Pipeline Studio compares retrieval over indexed chunks. Upload a PDF or paste your notes into a knowledge base, then come back."
          action={
            <Button asChild size="sm">
              <Link to="/knowledge-bases">Go to knowledge bases</Link>
            </Button>
          }
        />
      ) : (
        <div className="space-y-3">
          <section className="kf-panel p-4">
            <div className="grid gap-3 sm:grid-cols-[1.1fr_1fr]">
              <div>
                <label className="kf-label mb-1.5 block">Knowledge base</label>
                <select className="kf-select" value={kb?.id || ""} onChange={(event) => setKbId(event.target.value)}>
                  {readyBases.map((base) => (
                    <option key={base.id} value={base.id}>
                      {base.name} · {base.chunk_count} chunks · {base.embedding_model}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="kf-label mb-1.5 block">Experiment name (optional)</label>
                <input
                  className="kf-input"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="Chunking strategy sweep"
                />
              </div>
            </div>

            <div className="mt-3">
              <label className="kf-label mb-1.5 block">Question</label>
              <textarea
                className="kf-input min-h-[64px] py-2"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Ask the same question of every configuration…"
              />
            </div>

            <div className="mt-3">
              <div className="kf-label mb-1.5">Start from a preset</div>
              <div className="flex flex-wrap gap-1.5">
                {PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => kb && setVariants(preset.build(mergeConfig(DEFAULT_CONFIG, {
                      chunking_strategy: kb.chunking_strategy,
                      chunk_size: kb.chunk_size,
                      chunk_overlap: kb.chunk_overlap,
                      embedding_model: kb.embedding_model,
                    })))}
                    className="rounded-full border border-border bg-card px-2.5 py-1 text-[11px] font-medium text-muted-foreground transition hover:border-primary/40 hover:text-foreground"
                    title={preset.hint}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>
          </section>

          <div className="grid gap-3 lg:grid-cols-2">
            {variants.map((variant, index) => (
              <section key={index} className="kf-panel p-3">
                <div className="mb-2 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="flex h-5 w-5 items-center justify-center rounded bg-foreground font-mono text-[10px] text-background">
                      {LETTERS[index]}
                    </span>
                    <span className="text-[12.5px] font-medium text-foreground">Variant {LETTERS[index]}</span>
                  </div>
                  {variants.length > 2 ? (
                    <button
                      type="button"
                      onClick={() => setVariants((previous) => previous.filter((_, i) => i !== index))}
                      className="text-muted-foreground transition hover:text-destructive"
                      aria-label="Remove variant"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  ) : null}
                </div>
                <PipelineConfigForm
                  kbId={kb?.id}
                  value={variant}
                  onChange={(next) => updateVariant(index, next)}
                  showChunking
                  compact
                />
              </section>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {variants.length < 4 ? (
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  setVariants((previous) => [
                    ...previous,
                    { ...(previous[previous.length - 1] || DEFAULT_CONFIG), rerank: previous[previous.length - 1]?.rerank === "none" ? "heuristic-rerank" : "none" },
                  ])
                }
              >
                <Plus className="mr-1.5 h-3.5 w-3.5" /> Add variant
              </Button>
            ) : null}
            <Button size="sm" onClick={run} disabled={running || !query.trim() || variants.length < 2}>
              {running ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Play className="mr-1.5 h-3.5 w-3.5" />}
              {running ? "Starting…" : "Run comparison"}
            </Button>
            <span className="text-[11px] text-muted-foreground">
              {variants.length} of 2 to 4 variants · same question · retrieval only (no LLM). A variant with different chunking or embedding builds its own copy of the knowledge base first, so a run can show "preparing".
            </span>
          </div>
          {error ? <p className="text-[11.5px] text-destructive">{error}</p> : null}
        </div>
      )}

      <section className="mt-6">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="font-heading text-[13.5px] font-semibold text-foreground">Recent experiments</h2>
          <span className="font-mono text-[10px] text-muted-foreground">{experiments.data?.length ?? 0} saved</span>
        </div>
        {experiments.isPending ? (
          <div className="h-20 animate-pulse rounded-xl border border-border bg-muted/40" />
        ) : experiments.isError ? (
          <p className="rounded-xl border border-dashed border-destructive/40 p-4 text-[11.5px] text-destructive">
            Could not load experiments: {errorMessage(experiments.error)}{" "}
            <button type="button" className="underline" onClick={() => experiments.refetch()}>
              Try again
            </button>
          </p>
        ) : !experiments.data?.length ? (
          <p className="rounded-xl border border-dashed border-border p-4 text-[11.5px] text-muted-foreground">
            No saved experiments yet. Run a comparison and it will appear here with its full result set.
          </p>
        ) : (
          <div className="kf-panel divide-y divide-border">
            {experiments.data.map((experiment) => (
              <Link
                key={experiment.id}
                to="/studio/$experimentId"
                params={{ experimentId: experiment.id }}
                className="flex items-center gap-3 p-3 transition hover:bg-muted/40"
              >
                <Workflow className="h-4 w-4 shrink-0 text-muted-foreground" />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[12.5px] font-medium text-foreground">{experiment.name || "Untitled experiment"}</div>
                  <div className="mt-0.5 truncate text-[11px] italic text-muted-foreground">“{experiment.query}”</div>
                </div>
                {experiment.status === "preparing" ? (
                  <Chip tone="warning">preparing · building variant copies</Chip>
                ) : experiment.status === "failed" ? (
                  <Chip tone="danger">failed</Chip>
                ) : experiment.best_variant ? (
                  <Chip tone="success">{experiment.best_variant}</Chip>
                ) : (
                  <Chip>no best variant</Chip>
                )}
                <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                  {formatDate(experiment.created_date)}
                </span>
                <button
                  type="button"
                  onClick={(event) => remove(event, experiment)}
                  disabled={deleteMutation.isPending}
                  aria-label="Delete experiment"
                  className="text-muted-foreground transition hover:text-destructive"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}