import { Chip } from "@/components/kf/Primitives";
import { normaliseRerank, filterLabels } from "@/lib/ragConfig";
import MetricsGrid from "@/components/evaluation/MetricsGrid";
import RunComparison from "@/components/evaluation/RunComparison";

const num = (value) => (typeof value === "number" ? value.toFixed(2) : "—");
const LEVEL_TEXT = {
  chunk: "chunk level: a hit is a labelled chunk",
  document: "document level: a hit is any chunk of a labelled document",
  mixed: "mixed: some questions chunk-level, some document-level",
  none: "no question was scored",
};
const STATUS_TEXT = {
  stale_labels: "stale labels (not scored)",
  unlabelled: "no labels (not scored)",
  error: "retrieval error (not scored)",
};
const JUDGE_REASON = { not_configured: "no language model is configured" };

// One saved run exactly as the backend stored it. Nothing here is recomputed.
export default function RunDetail({ run, runs }) {
  const metrics = run.metrics || {};
  const judge = metrics.judge || null;
  const level = metrics.label_level || "none";
  const stale = metrics.stale_labels || 0;
  const previous = runs.find((row) => row.id !== run.id && row.created_date < run.created_date);
  const levelsDiffer = previous?.metrics?.label_level && previous.metrics.label_level !== level;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <Chip tone={level === "none" ? "warning" : "primary"}>label level: {level}</Chip>
        <Chip>{metrics.questions ?? 0} of {metrics.total_questions ?? 0} scored</Chip>
        <Chip>k={metrics.k ?? run.config?.top_k}</Chip>
        <Chip>rerank: {normaliseRerank(run.config?.rerank)}</Chip>
        {filterLabels(run.config?.filters || {}).map((label) => (
          <Chip key={label} tone="primary">{label}</Chip>
        ))}
        {metrics.chunk_level_questions || metrics.document_level_questions ? (
          <Chip>
            {metrics.chunk_level_questions ?? 0} chunk · {metrics.document_level_questions ?? 0} document
          </Chip>
        ) : null}
        {run.llm_eval ? <Chip tone="primary">LLM judge ran</Chip> : null}
      </div>
      <p className="text-[10.5px] leading-relaxed text-muted-foreground">{LEVEL_TEXT[level] || level}.</p>

      {stale ? (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-[11.5px] leading-relaxed text-amber-800">
          <strong>{stale} question{stale === 1 ? "" : "s"} with stale labels, left out of the averages.</strong> A label is stale
          when the chunk or document it points at is gone (re-chunked, re-uploaded or deleted) and could not be found again.
          Stale questions are never scored as zero; open them below and label them again.
        </div>
      ) : null}
      {metrics.reanchored_labels ? (
        <p className="text-[10.5px] text-muted-foreground">
          {metrics.reanchored_labels} chunk label{metrics.reanchored_labels === 1 ? " was" : "s were"} found again after re-chunking
          (same document, position and text), so those questions were still scored.
        </p>
      ) : null}
      {metrics.unlabelled ? <p className="text-[10.5px] text-muted-foreground">{metrics.unlabelled} question(s) have no labels and were not scored.</p> : null}
      {metrics.errors ? <p className="text-[10.5px] text-destructive">{metrics.errors} question(s) failed during retrieval and were not scored.</p> : null}
      {(metrics.warnings || []).map((warning) => (
        <p key={warning} className="rounded-md border border-border bg-muted/30 p-2 text-[10.5px] leading-relaxed text-muted-foreground">
          {warning}
        </p>
      ))}
      {judge?.requested && !judge.ran ? (
        <p className="text-[10.5px] text-muted-foreground">
          The LLM judge was requested but did not run: {JUDGE_REASON[judge.reason] || judge.reason || "reason not recorded"}.
        </p>
      ) : null}
      {judge?.ran ? (
        <p className="text-[10.5px] text-muted-foreground">
          LLM judge: {judge.judged} judged, {judge.failed} failed. It only judges scored questions that have an expected answer, and its score is an opinion.
        </p>
      ) : null}

      <MetricsGrid metrics={metrics} llmScore={run.llm_score} />

      <div className="mt-1">
        <RunComparison runs={runs} />
        {levelsDiffer ? (
          <p className="mt-1 text-[10.5px] text-amber-700">
            The previous run was scored at {previous.metrics.label_level} level and this one at {level} level: compare the averages with care.
          </p>
        ) : null}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[700px] border-collapse text-left">
          <thead>
            <tr className="border-b border-border">
              {["Question", "Level", "P@K", "R@K", "MRR", "NDCG", "Retrieved (top 3)"].map((header) => (
                <th key={header} className="kf-label px-2 py-1.5 text-[9px]">{header}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(run.per_question || []).map((row) => (
              <tr key={row.id} className="border-b border-border/70 align-top last:border-0">
                <td className="max-w-[280px] px-2 py-1.5">
                  <div className="truncate text-[11.5px] text-foreground" title={row.question}>{row.question}</div>
                  <div className="mt-0.5 font-mono text-[9px] text-muted-foreground">
                    {row.latency_ms ?? 0} ms · {row.total_relevant ?? 0} relevant labelled
                    {row.reanchored_labels ? ` · ${row.reanchored_labels} re-anchored` : ""}
                  </div>
                  {row.status !== "scored" ? (
                    <div className="mt-0.5 text-[10px] text-amber-700">
                      {STATUS_TEXT[row.status] || row.status}
                      {row.stale_labels ? `: ${Array.isArray(row.stale_labels) ? row.stale_labels.length : row.stale_labels} label(s)` : ""}
                      {row.error ? ` · ${row.error}` : ""}
                    </div>
                  ) : null}
                  {row.llm?.score != null ? <div className="mt-0.5 text-[9.5px] text-primary">judge {row.llm.score}/5 (opinion)</div> : null}
                  {row.llm?.error ? <div className="mt-0.5 text-[9.5px] text-muted-foreground">judge failed: {row.llm.error}</div> : null}
                </td>
                <td className="px-2 py-1.5 font-mono text-[10px] text-muted-foreground">{row.label_level || "—"}</td>
                <td className="px-2 py-1.5 font-mono text-[10.5px]">{num(row.metrics?.precision_at_k)}</td>
                <td className="px-2 py-1.5 font-mono text-[10.5px]">{num(row.metrics?.recall_at_k)}</td>
                <td className="px-2 py-1.5 font-mono text-[10.5px]">{num(row.metrics?.mrr)}</td>
                <td className="px-2 py-1.5 font-mono text-[10.5px]">{num(row.metrics?.ndcg_at_k)}</td>
                <td className="px-2 py-1.5">
                  <div className="flex flex-wrap gap-1">
                    {(row.retrieved || []).slice(0, 3).map((item) => (
                      <Chip key={item.chunk_id} tone={item.relevant ? "success" : "default"}>
                        #{item.rank}
                        {item.reranker && item.original_rank != null ? ` (${item.reranker}, was #${item.original_rank})` : ""}{" "}
                        {String(item.document_name || "").slice(0, 14)} · c{item.chunk_index}
                      </Chip>
                    ))}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
