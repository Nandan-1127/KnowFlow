import { ScoreBar } from "@/components/kf/Primitives";
import { pct } from "@/lib/format";

const METRICS = [
  { key: "precision_at_k", label: "Precision@K", hint: "Share of retrieved passages that are relevant." },
  { key: "recall_at_k", label: "Recall@K", hint: "Share of the labelled relevant items (documents or chunks) that were found." },
  { key: "map", label: "MAP", hint: "Mean average precision across ranks." },
  { key: "mrr", label: "MRR", hint: "1 / rank of the first relevant passage." },
  { key: "ndcg_at_k", label: "NDCG@K", hint: "Ranking quality with position discounting." },
];

export default function MetricsGrid({ metrics, llmScore }) {
  if (!metrics) return null;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
      {METRICS.map((metric) => {
        const missing = metrics[metric.key] == null;
        const value = Number(metrics[metric.key]) || 0;
        return (
          <div key={metric.key} className="rounded-lg border border-border bg-card p-2.5" title={metric.hint}>
            <div className="kf-label text-[9px]">{metric.label}</div>
            <div className="mt-1 font-heading text-[18px] font-semibold leading-none text-foreground">
              {missing ? "—" : value.toFixed(3)}
            </div>
            <ScoreBar className="mt-2" value={value} />
            <div className="mt-1 font-mono text-[9px] text-muted-foreground">{missing ? "no scored questions" : pct(value, 1)}</div>
          </div>
        );
      })}
      {llmScore ? (
        <div className="rounded-lg border border-primary/30 bg-primary/5 p-2.5">
          <div className="kf-label text-[9px]">LLM judge (opinion)</div>
          <div className="mt-1 font-heading text-[18px] font-semibold leading-none text-primary">
            {Number(llmScore).toFixed(1)}<span className="text-[11px] text-muted-foreground">/5</span>
          </div>
          <ScoreBar className="mt-2" value={Number(llmScore)} max={5} />
          <div className="mt-1 font-mono text-[9px] text-muted-foreground">a 1–5 opinion, not a measurement</div>
        </div>
      ) : null}
    </div>
  );
}