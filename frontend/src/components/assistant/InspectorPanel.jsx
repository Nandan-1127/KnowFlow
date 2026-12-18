import { useState } from "react";
import { Chip, KeyValue, LatencyBreakdown, ScoreBar } from "@/components/kf/Primitives";
import EvidenceList from "@/components/assistant/EvidenceList";
import AnswerBadges from "@/components/assistant/AnswerBadges";
import WorkflowTrace from "@/components/WorkflowTrace";
import { configLabel } from "@/lib/ragConfig";
import { fixed, pct } from "@/lib/format";

const TABS = [
  { id: "evidence", label: "Evidence" },
  { id: "query", label: "Query" },
  { id: "workflow", label: "Workflow" },
  { id: "timing", label: "Timing" },
];

export default function InspectorPanel({ message }) {
  const [tab, setTab] = useState("evidence");
  const analysis = message?.analysis;

  if (!message || !analysis) {
    return (
      <div className="kf-panel p-5">
        <h3 className="font-heading text-[13.5px] font-semibold text-foreground">Pipeline inspector</h3>
        <p className="mt-2 text-[11.5px] leading-relaxed text-muted-foreground">
          Ask a question to inspect the retrieved evidence, the rewritten query, the routing decisions and every
          workflow node with its latency.
        </p>
      </div>
    );
  }

  return (
    <div className="kf-panel overflow-hidden">
      <div className="border-b border-border px-3 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-heading text-[13px] font-semibold text-foreground">Pipeline inspector</h3>
          <span className="font-mono text-[10px] text-muted-foreground">{analysis.timings?.total ?? 0} ms</span>
        </div>
        <div className="mt-2 flex flex-wrap gap-1">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`rounded-md px-2 py-1 text-[11px] font-medium transition ${
                tab === item.id ? "bg-foreground text-background" : "text-muted-foreground hover:bg-muted"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <div className="border-b border-border px-3 py-2">
        <AnswerBadges traceId={message.trace_id} config={analysis.config} detailed />
      </div>

      <div className="max-h-[62vh] overflow-y-auto p-3">
        {tab === "evidence" ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Chip tone="primary">{analysis.evidence_count ?? message.evidence?.length ?? 0} passages</Chip>
              <Chip>{analysis.config?.retrieval_method}</Chip>
              <Chip>{analysis.chunk_source}</Chip>
            </div>
            <EvidenceList evidence={message.evidence || []} citations={message.citations || []} />
          </div>
        ) : null}

        {tab === "query" ? (
          <div className="space-y-3">
            <div>
              <div className="kf-label mb-1">Original query</div>
              <p className="rounded-md border border-border bg-muted/30 p-2 text-[11.5px] leading-relaxed text-foreground">
                {analysis.original_query}
              </p>
            </div>
            <div>
              <div className="kf-label mb-1">
                Executed query {analysis.rewritten === false ? "(not rewritten)" : analysis.rewritten ? "(rewritten)" : ""}
              </div>
              <p className="rounded-md border border-primary/25 bg-primary/5 p-2 text-[11.5px] leading-relaxed text-foreground">
                {analysis.query}
              </p>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="rounded-md border border-border p-2">
                <div className="kf-label">Intent</div>
                <div className="mt-0.5 text-[12px] font-medium text-foreground">{analysis.classification?.intent}</div>
              </div>
              <div className="rounded-md border border-border p-2">
                <div className="kf-label">Complexity</div>
                <div className="mt-0.5 text-[12px] font-medium text-foreground">{analysis.classification?.complexity}</div>
              </div>
            </div>
            {analysis.subqueries?.length ? (
              <div>
                <div className="kf-label mb-1">Decomposed subqueries</div>
                <ul className="space-y-1">
                  {analysis.subqueries.map((subquery) => (
                    <li key={subquery} className="rounded-md border border-border p-1.5 text-[11px] text-foreground">
                      {subquery}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            <div className="rounded-md border border-border p-2">
              <div className="kf-label mb-1">Retrieval quality</div>
              <div className="flex items-center gap-2">
                <ScoreBar value={analysis.assessment?.coverage || 0} tone="bg-chart-2" className="flex-1" />
                <span className="font-mono text-[10px] text-muted-foreground">
                  {pct(analysis.assessment?.coverage || 0)} coverage
                </span>
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                <Chip tone={analysis.assessment?.sufficient ? "success" : "warning"}>
                  {analysis.assessment?.sufficient ? "sufficient evidence" : "insufficient evidence"}
                </Chip>
                <Chip>{analysis.retries ?? 0} retries</Chip>
                <Chip>{analysis.outcome}</Chip>
              </div>
            </div>
            <div className="rounded-md border border-border p-2">
              <KeyValue label="config" value={configLabel(analysis.config)} />
              <KeyValue label="top k" value={analysis.config?.top_k} />
              <KeyValue label="chunk pool" value={analysis.chunk_note} />
            </div>
          </div>
        ) : null}

        {tab === "workflow" ? <WorkflowTrace nodes={analysis.nodes || []} /> : null}

        {tab === "timing" ? (
          <div className="space-y-3">
            <LatencyBreakdown timings={analysis.timings} />
            <div className="rounded-md border border-border p-2">
              <KeyValue label="total" value={`${analysis.timings?.total || 0} ms`} />
              <KeyValue label="retrieval" value={`${analysis.timings?.retrieval || 0} ms`} />
              <KeyValue label="rerank" value={`${analysis.timings?.rerank || 0} ms`} />
              <KeyValue label="generation" value={`${analysis.timings?.generation || 0} ms`} />
              <KeyValue label="nodes" value={`${(analysis.nodes || []).length} executed`} />
              <KeyValue label="retries" value={analysis.retries ?? 0} />
              <KeyValue label="top score" value={fixed(analysis.assessment?.top_score, 3)} />
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}