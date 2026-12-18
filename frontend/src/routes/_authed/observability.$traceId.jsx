import { createFileRoute, Link } from "@tanstack/react-router";
import { ArrowLeft, AlertTriangle } from "lucide-react";
import WorkflowTrace from "@/components/WorkflowTrace";
import { Chip, KeyValue, LatencyBreakdown, StatusPill } from "@/components/kf/Primitives";
import { errorMessage, useTrace } from "@/lib/api/hooks";
import { traceReason } from "@/lib/traceReason";
import { formatDate } from "@/lib/format";

// Labels for the `models` object exactly as the backend stores it; any other key is listed below them under its own name.
const MODEL_ROWS = [
  ["embedding", "embedding"],
  ["embedding_models", "embeddings"],
  ["retrieval", "retrieval"],
  ["rerank", "rerank"],
  ["generation", "generation"],
  ["llm", "LLM model"],
  ["llm_used", "LLM used"],
  ["llm_fallback_reason", "fallback reason"],
  ["judge", "judge"],
  ["chunk_source", "chunk source"],
  ["chunk_count", "chunk pool"],
];

function formatModel(value) {
  if (Array.isArray(value)) return value.join(", ") || "—";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (value && typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export const Route = createFileRoute("/_authed/observability/$traceId")({ component: TracePage });

function TracePage() {
  const { traceId } = Route.useParams();
  const query = useTrace(traceId);
  const data = query.data;

  if (query.isPending) return <div className="h-48 animate-pulse rounded-xl border border-border bg-muted/40" />;
  if (query.isError) {
    const missing = query.error?.status === 404;
    return (
      <div>
        <Link to="/observability" className="mb-4 inline-flex items-center gap-1 text-[11.5px] text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-3 w-3" /> Observability
        </Link>
        <p role="alert" className="text-[13px] text-muted-foreground">
          {missing ? "This trace does not exist (or is not in your workspace)." : `Could not load this trace: ${errorMessage(query.error)}`}
        </p>
      </div>
    );
  }

  const { trace, kb } = data;
  const reason = traceReason(trace);

  return (
    <div>
      <Link
        to="/observability"
        className="mb-4 inline-flex items-center gap-1 text-[11.5px] text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="h-3 w-3" /> Observability
      </Link>

      <div className="mb-4 border-b border-border pb-4">
        <div className="kf-label mb-1.5">Trace · {formatDate(trace.created_date)}</div>
        <h1 className="max-w-3xl font-heading text-[1.25rem] font-semibold leading-snug tracking-tight text-foreground">
          {trace.query || "(no query recorded)"}
        </h1>
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <StatusPill status={trace.status} />
          <Chip tone="primary">{trace.kind}</Chip>
          <Chip>{kb?.name || "no knowledge base on this trace"}</Chip>
          <Chip>{trace.outcome || "no outcome recorded"}</Chip>
          {trace.retries ? <Chip tone="warning">{trace.retries} retries</Chip> : null}
        </div>
      </div>

      {reason ? (
        <div
          role={trace.status === "error" ? "alert" : "status"}
          className={`mb-3 flex items-start gap-2 rounded-lg border p-3 ${
            trace.status === "error" ? "border-red-200 bg-red-50" : "border-amber-200 bg-amber-50"
          }`}
        >
          <AlertTriangle className={`mt-0.5 h-4 w-4 shrink-0 ${trace.status === "error" ? "text-red-600" : "text-amber-600"}`} />
          <div>
            <div className={`text-[12px] font-medium ${trace.status === "error" ? "text-red-800" : "text-amber-800"}`}>
              {trace.status === "error" ? "Execution error" : "Warning"}
            </div>
            <p className={`mt-0.5 text-[11.5px] leading-relaxed ${trace.status === "error" ? "text-red-700" : "text-amber-700"}`}>{reason}</p>
            {trace.status === "warning" ? (
              <p className="mt-1 text-[10.5px] text-amber-700/90">
                The run finished and returned a result; the answer was built by the extractive fallback instead of an LLM.
              </p>
            ) : null}
          </div>
        </div>
      ) : null}

      <div className="grid gap-3 lg:grid-cols-[1fr_1fr]">
        <section className="kf-panel p-4">
          <h2 className="mb-3 font-heading text-[13px] font-semibold text-foreground">Latency</h2>
          <LatencyBreakdown
            timings={{
              total: trace.total_ms,
              retrieval: trace.retrieval_ms,
              rerank: trace.rerank_ms,
              generation: trace.generation_ms,
            }}
          />
          <div className="mt-3 grid grid-cols-2 gap-x-4">
            <div>
              <KeyValue label="total" value={`${trace.total_ms || 0} ms`} />
              <KeyValue label="retrieval" value={`${trace.retrieval_ms || 0} ms`} />
              <KeyValue label="rerank" value={`${trace.rerank_ms || 0} ms`} />
              <KeyValue label="generation" value={`${trace.generation_ms || 0} ms`} />
            </div>
            <div>
              <KeyValue label="candidates" value={trace.candidate_count || 0} />
              <KeyValue label="evidence" value={trace.evidence_count || 0} />
              <KeyValue label="retries" value={trace.retries || 0} />
              <KeyValue label="nodes" value={(trace.nodes || []).length} />
            </div>
          </div>
        </section>

        <section className="kf-panel p-4">
          <h2 className="mb-3 font-heading text-[13px] font-semibold text-foreground">Models & configuration</h2>
          <div className="space-y-1">
            {MODEL_ROWS.filter(([key]) => trace.models?.[key] !== undefined && trace.models?.[key] !== null).map(([key, label]) => (
              <KeyValue key={key} label={label} value={formatModel(trace.models[key])} />
            ))}
            {Object.keys(trace.models || {})
              .filter((key) => !MODEL_ROWS.some(([known]) => known === key) && trace.models[key] !== null)
              .map((key) => (
                <KeyValue key={key} label={key} value={formatModel(trace.models[key])} />
              ))}
            <KeyValue label="retrieval method" value={trace.config?.retrieval_method || "—"} />
            <KeyValue label="top k" value={trace.config?.top_k ?? "—"} />
            <KeyValue label="max retries" value={trace.config?.max_retries ?? "—"} />
            {!trace.models || !Object.keys(trace.models).length ? (
              <p className="text-[11px] text-muted-foreground">No models were recorded for this trace.</p>
            ) : null}
          </div>
          {trace.classification ? (
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Chip>intent · {trace.classification.intent}</Chip>
              <Chip>complexity · {trace.classification.complexity}</Chip>
              <Chip>route · {trace.classification.route}</Chip>
            </div>
          ) : null}
          {trace.subqueries?.length ? (
            <div className="mt-3">
              <div className="kf-label mb-1">Subqueries</div>
              <ul className="space-y-1">
                {trace.subqueries.map((subquery) => (
                  <li key={subquery} className="rounded border border-border p-1.5 text-[11px] text-foreground">
                    {subquery}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      </div>

      <section className="kf-panel mt-3 p-4">
        <h2 className="mb-3 font-heading text-[13px] font-semibold text-foreground">Node execution & transitions</h2>
        <WorkflowTrace nodes={trace.nodes || []} />
      </section>
    </div>
  );
}