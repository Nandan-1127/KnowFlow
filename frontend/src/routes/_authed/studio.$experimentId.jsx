import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { ArrowLeft, Loader2, Trash2 } from "lucide-react";
import VariantResult from "@/components/studio/VariantResult";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/kf/Primitives";
import { isNotFound } from "@/lib/api/adapters";
import { useDeleteExperiment, useExperiment } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { formatDate } from "@/lib/format";

export const Route = createFileRoute("/_authed/studio/$experimentId")({ component: ExperimentPage });

function ExperimentPage() {
  const { experimentId } = Route.useParams();
  const navigate = useNavigate();
  const { data, isPending, isError, error, refetch } = useExperiment(experimentId);
  const deleteMutation = useDeleteExperiment();

  if (isPending) return <div className="h-48 animate-pulse rounded-xl border border-border bg-muted/40" />;
  if (isError || !data?.experiment) {
    return (
      <div className="space-y-2">
        <p className="text-[13px] text-muted-foreground">
          {isNotFound(error) || !isError ? "This experiment no longer exists." : `Could not load this experiment: ${errorMessage(error)}`}
        </p>
        {isError && !isNotFound(error) ? (
          <Button size="sm" variant="outline" onClick={() => refetch()}>
            Try again
          </Button>
        ) : null}
        <div>
          <Link to="/studio" className="text-[11.5px] text-primary hover:underline">
            Pipeline Studio
          </Link>
        </div>
      </div>
    );
  }

  const { experiment, kb } = data;
  const results = experiment.results || [];
  const preparing = experiment.status === "preparing";
  const failedCount = results.filter((result) => result.status === "error").length;
  const best = results.find((result) => result.is_best);

  const remove = async () => {
    if (!window.confirm(`Delete "${experiment.name || "this experiment"}"? Its trace stays in Observability.`)) return;
    try {
      await deleteMutation.mutateAsync(experimentId);
      navigate({ to: "/studio" });
    } catch {
      /* the global toast shows the message */
    }
  };

  return (
    <div>
      <Link to="/studio" className="mb-4 inline-flex items-center gap-1 text-[11.5px] text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-3 w-3" /> Pipeline Studio
      </Link>

      <div className="mb-4 flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
        <div className="min-w-0">
          <div className="kf-label mb-1.5">Experiment · {formatDate(experiment.created_date)}</div>
          <h1 className="font-heading text-[1.4rem] font-semibold tracking-tight text-foreground">
            {experiment.name || "Untitled experiment"}
          </h1>
          <p className="mt-1 max-w-2xl text-[12.5px] italic leading-relaxed text-muted-foreground">“{experiment.query}”</p>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <Chip tone="primary">{kb?.name || "knowledge base"}</Chip>
            <Chip>{results.length} variants</Chip>
            {preparing ? (
              <Chip tone="warning">preparing</Chip>
            ) : experiment.status === "failed" ? (
              <Chip tone="danger">all variants failed</Chip>
            ) : experiment.best_variant ? (
              <Chip tone="success">best · {experiment.best_variant}</Chip>
            ) : (
              <Chip>no best variant</Chip>
            )}
            {failedCount && !preparing ? <Chip tone="danger">{failedCount} failed</Chip> : null}
            {experiment.total_ms != null ? <Chip>{experiment.total_ms} ms (excludes copy build time)</Chip> : null}
          </div>
        </div>
        <Button size="sm" variant="ghost" onClick={remove} disabled={deleteMutation.isPending} aria-label="Delete experiment">
          <Trash2 className="h-3.5 w-3.5" />
        </Button>
      </div>

      {preparing ? (
        <div className="mb-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-[11.5px] leading-relaxed text-amber-800">
          <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin" />
          <span>
            Preparing: variants with different chunking or embedding need their own copy of the knowledge base, which is
            being built in the background. This page checks again every few seconds and stops when the experiment is done.
          </span>
        </div>
      ) : null}

      <div className={`grid gap-3 ${results.length > 2 ? "lg:grid-cols-2 xl:grid-cols-3" : "lg:grid-cols-2"}`}>
        {results.map((result, index) => (
          <VariantResult key={`${result.label}-${index}`} result={result} index={index} isBest={Boolean(result.is_best)} />
        ))}
      </div>

      {best ? (
        <p className="mt-4 rounded-lg border border-border bg-muted/30 p-3 text-[11px] leading-relaxed text-muted-foreground">
          &ldquo;Best&rdquo; is the variant with the highest mean top-3 score (the rerank score when reranked). That is a
          similarity score, not a relevance judgement: it does not know which passages are correct. To measure that, label
          questions in the Evaluation Lab. Two variants can share a label because it leaves out chunking and top K.
        </p>
      ) : null}
    </div>
  );
}
