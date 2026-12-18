import { Chip, ScoreBar } from "@/components/kf/Primitives";
import { fixed } from "@/lib/format";

function Delta({ value }) {
  if (!value) return null;
  const up = value > 0;
  return (
    <span className={up ? "font-mono text-[9.5px] text-emerald-600" : "font-mono text-[9.5px] text-amber-600"}>
      {up ? `▲${value}` : `▼${Math.abs(value)}`}
    </span>
  );
}

export default function EvidenceList({ evidence = [], citations = [] }) {
  if (!evidence.length) {
    return (
      <p className="text-[11.5px] leading-relaxed text-muted-foreground">
        No passages were retrieved for this answer. Check the knowledge base has indexed documents, or loosen the filters.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      {evidence.map((item, index) => {
        const cited = citations.includes(index + 1);
        return (
          <article
            key={item.chunk_id || `${item.document_name}-${index}`}
            className={`rounded-lg border p-2.5 transition ${
              cited ? "border-primary/40 bg-primary/[0.03]" : "border-border bg-card"
            }`}
          >
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="flex h-4 min-w-4 items-center justify-center rounded bg-foreground px-1 font-mono text-[9.5px] text-background">
                {index + 1}
              </span>
              <span className="truncate text-[11.5px] font-medium text-foreground">{item.document_name}</span>
              {item.page !== null && item.page !== undefined ? <Chip>p.{item.page}</Chip> : null}
              {item.section ? <Chip>{String(item.section).slice(0, 22)}</Chip> : null}
              <span className="ml-auto flex items-center gap-1.5">
                <Delta value={item.rank_delta} />
                <span className="font-mono text-[10px] text-muted-foreground">
                  {item.rerank_score != null ? `${item.reranker || "rerank"} ${fixed(item.rerank_score, 3)}` : fixed(item.score, 3)}
                </span>
              </span>
            </div>
            <ScoreBar
              className="mt-1.5"
              value={item.rerank_score ?? item.score ?? 0}
              tone={cited ? "bg-primary" : "bg-primary/40"}
            />
            <p className="mt-1.5 whitespace-pre-wrap text-[11px] leading-relaxed text-foreground/80">
              {item.snippet || "No snippet stored for this passage."}
            </p>
            <div className="mt-1 flex flex-wrap gap-2 font-mono text-[9px] text-muted-foreground">
              <span>dense {item.dense_score == null ? "—" : fixed(item.dense_score, 3)}</span>
              <span>bm25 {item.bm25_score == null ? "—" : fixed(item.bm25_score, 3)}</span>
              <span>rank #{item.rank}</span>
              {item.score != null && item.rerank_score != null ? <span>retrieval {fixed(item.score, 3)}</span> : null}
              {item.rerank_rank ? (
                <span>
                  {item.reranker || "rerank"}: {item.original_rank != null ? `#${item.original_rank} → ` : ""}#{item.rerank_rank}
                </span>
              ) : null}
            </div>
          </article>
        );
      })}
    </div>
  );
}