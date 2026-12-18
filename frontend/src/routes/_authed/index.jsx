import { createFileRoute, Link } from "@tanstack/react-router";
import { useMemo } from "react";
import {
  Activity,
  ArrowRight,
  Database,
  FlaskConical,
  MessageSquarePlus,
  Plus,
  Sparkles,
  Workflow,
} from "lucide-react";
import PageHeader from "@/components/PageHeader";
import StatCard from "@/components/StatCard";
import EmptyState from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Chip, StatusPill } from "@/components/kf/Primitives";
import { useWorkspaceStats } from "@/lib/api/hooks";
import { statsToLegacy } from "@/lib/api/adapters";
import { errorMessage } from "@/lib/api/hooks/errors";
import { CHUNKING_OPTIONS, EMBEDDING_OPTIONS, labelFor } from "@/lib/ragConfig";
import { useWorkspace } from "@/lib/WorkspaceContext";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_authed/")({ component: OverviewPage });

function OverviewPage() {
  const { workspaceId, workspace, loading: workspaceLoading } = useWorkspace();
  const statsQuery = useWorkspaceStats(workspaceId);
  const stats = useMemo(() => (statsQuery.data ? statsToLegacy(statsQuery.data) : null), [statsQuery.data]);
  const loading = Boolean(workspaceId) && statsQuery.isPending;

  const steps = [
    {
      icon: Database,
      title: "Add your first knowledge base",
      body: "Upload a PDF, DOCX or TXT file (or paste your notes), pick a chunking strategy, and watch the pipeline index it.",
      done: (stats?.documents || 0) > 0,
      to: "/knowledge-bases",
      cta: "Knowledge bases",
    },
    {
      icon: MessageSquarePlus,
      title: "Ask a grounded question",
      body: "Every answer opens the evidence, the rewritten query and the routing decisions behind it.",
      done: (stats?.conversations || 0) > 0,
      to: "/assistant",
      cta: "Open assistant",
    },
    {
      icon: FlaskConical,
      title: "Run your first comparison",
      body: "Change one setting at a time in Pipeline Studio — that is the whole method behind a good experiment.",
      done: (stats?.experiments || 0) > 0,
      to: "/studio",
      cta: "Pipeline Studio",
    },
  ];

  const hasData = (stats?.chunks || 0) > 0;
  const bases = stats?.recent_knowledge_bases || [];
  const experiments = stats?.recent_experiments || [];
  const traces = stats?.recent_traces || [];

  return (
    <div>
      <PageHeader
        eyebrow={`Workspace · ${workspace?.name || "loading"}`}
        title="Overview"
        description="A working lab for retrieval pipelines. Index documents, inspect every retrieved passage, and prove which configuration actually performs better."
        actions={
          <>
            <Button asChild variant="outline" size="sm">
              <Link to="/assistant">
                <MessageSquarePlus className="mr-1.5 h-3.5 w-3.5" /> Ask the assistant
              </Link>
            </Button>
            <Button asChild size="sm">
              <Link to="/knowledge-bases">
                <Plus className="mr-1.5 h-3.5 w-3.5" /> New knowledge base
              </Link>
            </Button>
          </>
        }
      />

      {statsQuery.isError ? (
        <p className="mb-3 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-[12px] text-destructive">
          Could not load workspace stats: {errorMessage(statsQuery.error)}
        </p>
      ) : null}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="Documents"
          value={loading || workspaceLoading ? "—" : stats?.documents ?? 0}
          hint={`${stats?.knowledge_bases || 0} knowledge bases`}
          icon={Database}
        />
        <StatCard
          label="Indexed chunks"
          value={loading ? "—" : (stats?.chunks ?? 0).toLocaleString("en-US")}
          hint={hasData ? "ready for retrieval" : "upload a document to start"}
          icon={Workflow}
        />
        <StatCard
          label="Conversations"
          value={loading ? "—" : stats?.conversations ?? 0}
          hint={`${stats?.traces || 0} pipeline traces`}
          icon={MessageSquarePlus}
        />
        <StatCard
          label="Avg pipeline"
          value={stats?.avg_latency ? `${stats.avg_latency} ms` : "—"}
          hint={stats?.avg_latency ? "across recent traces" : "no traces yet"}
          icon={Activity}
        />
      </div>

      {!hasData && !loading && !statsQuery.isError ? (
        <div className="mt-3">
          <EmptyState
            icon={Sparkles}
            title="Start with a knowledge base"
            description="Create a base with a study-notes preset, upload a lecture PDF or paste your notes, and the pipeline will extract, chunk and embed them in a few seconds."
            action={
              <Button asChild size="sm">
                <Link to="/knowledge-bases">
                  <Plus className="mr-1.5 h-3.5 w-3.5" /> Create knowledge base
                </Link>
              </Button>
            }
          />
        </div>
      ) : null}

      <div className="mt-3 grid gap-3 lg:grid-cols-[1.15fr_1fr]">
        <section className="kf-panel p-5">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="font-heading text-[15px] font-semibold text-foreground">Indexing status</h2>
              <p className="mt-0.5 text-[11.5px] text-muted-foreground">Extraction → chunking → embeddings</p>
            </div>
            <Link to="/knowledge-bases" className="text-[11.5px] font-medium text-primary hover:underline">
              All bases
            </Link>
          </div>
          {!bases.length ? (
            <p className="rounded-lg border border-dashed border-border p-3 text-[11.5px] text-muted-foreground">
              No knowledge bases in this workspace yet.
            </p>
          ) : (
            <ul className="divide-y divide-border">
              {bases.map((base) => (
                <li key={base.id} className="flex items-center gap-3 py-3">
                  <div className="min-w-0 flex-1">
                    <Link
                      to="/knowledge-bases/$kbId"
                      params={{ kbId: base.id }}
                      className="truncate text-[13px] font-medium text-foreground hover:text-primary"
                    >
                      {base.name}
                    </Link>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      <Chip>{labelFor(CHUNKING_OPTIONS, base.chunking_strategy)}</Chip>
                      <Chip>{labelFor(EMBEDDING_OPTIONS, base.embedding_model)}</Chip>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {base.document_count || 0} docs · {base.chunk_count || 0} chunks
                      </span>
                    </div>
                  </div>
                  <StatusPill status={base.status} />
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="kf-panel p-5">
          <div className="mb-4">
            <h2 className="font-heading text-[15px] font-semibold text-foreground">New to experiments?</h2>
            <p className="mt-0.5 text-[11.5px] text-muted-foreground">Three steps, one variable at a time</p>
          </div>
          <ol className="space-y-3">
            {steps.map((step, index) => {
              const Icon = step.icon;
              return (
                <li key={step.title} className="flex gap-3">
                  <span
                    className={cn(
                      "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border font-mono text-[10px]",
                      step.done
                        ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                        : "border-border bg-muted/50 text-muted-foreground"
                    )}
                  >
                    {step.done ? "✓" : index + 1}
                  </span>
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 text-[12.5px] font-medium text-foreground">
                      <Icon className="h-3.5 w-3.5 text-primary" strokeWidth={1.8} />
                      {step.title}
                    </div>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">{step.body}</p>
                    <Link to={step.to} className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline">
                      {step.cta} <ArrowRight className="h-3 w-3" />
                    </Link>
                  </div>
                </li>
              );
            })}
          </ol>
          <Link
            to="/documentation"
            className="mt-4 inline-flex items-center gap-1 text-[11.5px] font-medium text-primary hover:underline"
          >
            Read the experiment playbook <ArrowRight className="h-3 w-3" />
          </Link>
        </section>
      </div>

      <div className="mt-3 grid gap-3 lg:grid-cols-[1fr_1.15fr]">
        <section className="kf-panel p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-heading text-[15px] font-semibold text-foreground">Recent experiments</h2>
            <Link to="/studio" className="text-[11.5px] font-medium text-primary hover:underline">
              Studio
            </Link>
          </div>
          {!experiments.length ? (
            <p className="rounded-lg border border-dashed border-border p-3 text-[11.5px] text-muted-foreground">
              No experiments saved yet. Run one comparison in Pipeline Studio and it will show up here.
            </p>
          ) : (
            <div className="space-y-3">
              {experiments.map((experiment) => (
                <Link
                  key={experiment.id}
                  to="/studio/$experimentId"
                  params={{ experimentId: experiment.id }}
                  className="block rounded-lg border border-border p-3 transition hover:border-primary/30"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="truncate text-[13px] font-medium text-foreground">{experiment.name || "Untitled experiment"}</div>
                    {experiment.status === "completed" ? (
                      experiment.best_variant ? <Chip tone="success">best · {experiment.best_variant}</Chip> : null
                    ) : (
                      <Chip tone={experiment.status === "failed" ? "danger" : "warning"}>{experiment.status}</Chip>
                    )}
                  </div>
                  <p className="mt-1 line-clamp-1 text-[11.5px] italic text-muted-foreground">“{experiment.query}”</p>
                  <div className="mt-2 flex items-center justify-between font-mono text-[10px] text-muted-foreground">
                    <span>{experiment.variant_count} variants</span>
                    <span>{formatDate(experiment.created_date)}</span>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </section>

        <section className="kf-panel p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-heading text-[15px] font-semibold text-foreground">Recent pipeline traces</h2>
            <Link to="/observability" className="text-[11.5px] font-medium text-primary hover:underline">
              Observability
            </Link>
          </div>
          {!traces.length ? (
            <p className="rounded-lg border border-dashed border-border p-3 text-[11.5px] text-muted-foreground">
              No traces recorded yet. Ask a question and the full workflow will be traced here.
            </p>
          ) : (
            <div className="space-y-2.5">
              {traces.map((trace) => {
                const total = Math.max(1, trace.total_ms || 1);
                return (
                  <Link
                    key={trace.id}
                    to="/observability/$traceId"
                    params={{ traceId: trace.id }}
                    className="block rounded-lg border border-border p-3 transition hover:border-primary/30"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-[12.5px] text-foreground">{trace.query}</span>
                      <Chip>{trace.kind}</Chip>
                    </div>
                    <div className="mt-2 flex items-center gap-3">
                      <div className="h-1 flex-1 overflow-hidden rounded-full bg-muted">
                        <div
                          className="h-full rounded-full bg-primary/70"
                          style={{ width: `${Math.min(100, ((trace.retrieval_ms || 0) / total) * 100)}%` }}
                        />
                      </div>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {trace.total_ms || 0} ms · {trace.candidate_count || 0} cand · {trace.retries || 0} retr
                      </span>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}