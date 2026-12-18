import { createFileRoute, Link } from "@tanstack/react-router";
import { useState } from "react";
import { Activity, AlertTriangle, ArrowRight, RefreshCw } from "lucide-react";
import PageHeader from "@/components/PageHeader";
import StatCard from "@/components/StatCard";
import EmptyState from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Chip, Segmented, StatusPill } from "@/components/kf/Primitives";
import { TRACE_PAGE_SIZE, errorMessage, useTraceStats, useTraces } from "@/lib/api/hooks";
import { useWorkspace } from "@/lib/WorkspaceContext";
import { formatDate } from "@/lib/format";
import { traceReason } from "@/lib/traceReason";

export const Route = createFileRoute("/_authed/observability/")({ component: ObservabilityPage });

const KIND_OPTIONS = [
  { value: "", label: "All" },
  { value: "assistant", label: "Assistant" },
  { value: "studio", label: "Studio" },
  { value: "evaluation", label: "Evaluation" },
];

const STATUS_OPTIONS = [
  { value: "", label: "Any" },
  { value: "ok", label: "OK" },
  { value: "warning", label: "Warning" },
  { value: "error", label: "Error" },
];

function ObservabilityPage() {
  const { workspaceId } = useWorkspace();
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(0);

  const stats = useTraceStats(workspaceId);
  const traces = useTraces(workspaceId, {
    kind: kind || undefined,
    status: status || undefined,
    limit: TRACE_PAGE_SIZE,
    offset: page * TRACE_PAGE_SIZE,
  });
  const rows = traces.data || [];
  const refresh = () => {
    stats.refetch();
    traces.refetch();
  };
  const pickKind = (value) => { setKind(value); setPage(0); };
  const pickStatus = (value) => { setStatus(value); setPage(0); };

  return (
    <div>
      <PageHeader
        eyebrow="Traces"
        title="Observability"
        description="Every pipeline execution, with its latency split, node-level execution, retry count and outcome."
        actions={
          <Button size="sm" variant="outline" onClick={refresh}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> Refresh
          </Button>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Traces" value={stats.data?.total ?? "—"} hint="all executions" icon={Activity} />
        <StatCard
          label="Avg total"
          value={stats.data ? `${stats.data.avg_total_ms} ms` : "—"}
          hint={`retrieval ${stats.data?.avg_retrieval_ms ?? 0} ms · last 100 traces`}
        />
        <StatCard label="Warnings" value={stats.data?.warnings ?? "—"} hint="LLM fell back to the extractive answer" />
        <StatCard label="Errors" value={stats.data?.errors ?? "—"} hint={`${stats.data?.retries ?? 0} retries in the last 100 traces`} />
      </div>
      {stats.isError ? (
        <p role="alert" className="mt-2 text-[11.5px] text-red-700">Could not load the stats: {errorMessage(stats.error)}</p>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Segmented options={KIND_OPTIONS} value={kind} onChange={pickKind} />
        <Segmented options={STATUS_OPTIONS} value={status} onChange={pickStatus} />
        <span className="font-mono text-[10px] text-muted-foreground">{rows.length} shown</span>
      </div>

      <div className="mt-3">
        {traces.isError ? (
          <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-[12px] text-red-800">
            Could not load traces: {errorMessage(traces.error)}{" "}
            <button type="button" className="underline" onClick={refresh}>Try again</button>
          </div>
        ) : traces.isPending ? (
          <div className="h-28 animate-pulse rounded-xl border border-border bg-muted/40" />
        ) : !rows.length ? (
          page > 0 ? (
            <EmptyState icon={Activity} title="No more traces" description="That page is empty. Go back to the previous page." />
          ) : (
            <EmptyState
              icon={Activity}
              title={kind || status ? "No traces match these filters" : "No traces yet"}
              description={
                kind || status
                  ? "Change or clear the kind and status filters."
                  : "Ask the assistant a question, run a comparison or an evaluation — each one records a trace."
              }
            />
          )
        ) : (
          <div className="kf-panel divide-y divide-border">
            {rows.map((trace) => {
              const total = Math.max(1, trace.total_ms || 1);
              const reason = traceReason(trace);
              return (
                <Link
                  key={trace.id}
                  to="/observability/$traceId"
                  params={{ traceId: trace.id }}
                  className="group flex flex-wrap items-center gap-3 p-3 transition hover:bg-muted/40"
                >
                  <Chip tone={trace.kind === "assistant" ? "primary" : "default"}>{trace.kind}</Chip>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12.5px] text-foreground">{trace.query || "(no query)"}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[9.5px] text-muted-foreground">
                      <span>{formatDate(trace.created_date)}</span>
                      <span>·</span>
                      <span>{trace.config?.retrieval_method || "—"}</span>
                      <span>·</span>
                      <span>{trace.candidate_count || 0} candidates</span>
                      <span>·</span>
                      <span>{trace.retries || 0} retries</span>
                    </div>
                    {reason ? (
                      <div
                        className={`mt-1 flex items-start gap-1 text-[10.5px] leading-snug ${
                          trace.status === "error" ? "text-red-700" : "text-amber-700"
                        }`}
                      >
                        <AlertTriangle className="mt-px h-3 w-3 shrink-0" />
                        <span className="line-clamp-2">{reason}</span>
                      </div>
                    ) : null}
                  </div>
                  <div className="w-28 shrink-0">
                    <div className="flex h-1.5 overflow-hidden rounded-full bg-muted">
                      <div className="h-full bg-primary" style={{ width: `${((trace.retrieval_ms || 0) / total) * 100}%` }} />
                      <div className="h-full bg-chart-3" style={{ width: `${((trace.rerank_ms || 0) / total) * 100}%` }} />
                      <div className="h-full bg-chart-4" style={{ width: `${((trace.generation_ms || 0) / total) * 100}%` }} />
                    </div>
                    <div className="mt-1 text-right font-mono text-[9.5px] text-muted-foreground">{trace.total_ms || 0} ms</div>
                  </div>
                  <StatusPill status={trace.status} />
                  <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" />
                </Link>
              );
            })}
          </div>
        )}
      </div>

      {page > 0 || rows.length === TRACE_PAGE_SIZE ? (
        <div className="mt-3 flex items-center justify-end gap-2">
          <span className="font-mono text-[10px] text-muted-foreground">page {page + 1}</span>
          <Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
          <Button size="sm" variant="outline" disabled={rows.length < TRACE_PAGE_SIZE} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      ) : null}
    </div>
  );
}
