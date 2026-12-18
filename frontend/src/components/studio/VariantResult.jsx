import { Chip, KeyValue, ScoreBar } from "@/components/kf/Primitives";
import { CHUNKING_OPTIONS, RETRIEVAL_OPTIONS, labelFor, rerankWord, filterLabels } from "@/lib/ragConfig";
import { fixed } from "@/lib/format";

const LETTERS = ["A", "B", "C", "D"];

function RankChange({ before, after }) {
  if (before == null || after == null) return null;
  if (before === after) return <span className="font-mono text-[9.5px] text-muted-foreground">#{before} → #{after}</span>;
  const up = after < before;
  return (
    <span className={`font-mono text-[9.5px] ${up ? "text-emerald-600" : "text-amber-600"}`}>
      #{before} → #{after} {up ? "▲" : "▼"}
    </span>
  );
}

// One variant of a saved experiment, exactly as stored: `status` is preparing | done | error, `ranking` rows carry the
// position before (`original_rank`) and after (`new_rank`) reranking, and `reranker` is the label the backend used.
export default function VariantResult({ result, index, isBest }) {
  const config = result.config || {};
  const ranking = result.ranking || [];
  const reranker = ranking.find((row) => row.reranker)?.reranker || null;
  const failed = result.status === "error";
  const waiting = result.status === "preparing";

  return (
    <article className={`kf-panel flex flex-col overflow-hidden ${isBest ? "ring-1 ring-primary/40" : ""}`}>
      <div className="border-b border-border p-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-foreground font-mono text-[10px] text-background">
              {LETTERS[index] || index + 1}
            </span>
            <span className="truncate text-[12.5px] font-medium text-foreground">
              {labelFor(RETRIEVAL_OPTIONS, config.retrieval_method)} · {rerankWord(config.rerank)}
            </span>
          </div>
          {isBest ? <Chip tone="success">best</Chip> : null}
          {failed ? <Chip tone="danger">failed</Chip> : null}
          {waiting ? <Chip tone="warning">preparing</Chip> : null}
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          <Chip>embedding: {config.embedding_model}</Chip>
          <Chip>chunking: {config.chunking_strategy ? labelFor(CHUNKING_OPTIONS, config.chunking_strategy) : "KB setting"}</Chip>
          {config.chunk_size ? <Chip>size {config.chunk_size}</Chip> : null}
          {config.chunk_overlap != null ? <Chip>overlap {config.chunk_overlap}</Chip> : null}
          <Chip>k={config.top_k}</Chip>
        {filterLabels(config.filters || {}).map((label) => (
          <Chip key={label} tone="primary">{label}</Chip>
        ))}
          {reranker ? <Chip>rerank: {reranker}</Chip> : null}
          {result.is_shadow ? <Chip tone="primary">own copy of the KB (shadow)</Chip> : null}
        </div>
      </div>

      {failed ? (
        <div className="m-3 rounded-md border border-destructive/40 p-2.5 text-[11.5px] leading-relaxed text-destructive">
          This variant failed: {result.error || "no reason recorded"}
          <p className="mt-1 text-muted-foreground">The other variants are unaffected.</p>
        </div>
      ) : waiting ? (
        <p className="m-3 text-[11.5px] leading-relaxed text-muted-foreground">
          Waiting for this variant&apos;s knowledge base copy to be built. This page refreshes by itself.
        </p>
      ) : (
        <>
          <div className="border-b border-border p-3">
            <div className="flex items-center gap-2">
              <ScoreBar value={result.mean_top_score || 0} className="flex-1" />
              <span className="font-mono text-[10px] text-muted-foreground">
                {result.mean_top_score == null ? "—" : fixed(result.mean_top_score, 3)} mean top-3 score
              </span>
            </div>
            <div className="mt-2 rounded-md border border-border p-2">
              <KeyValue label="retrieval" value={`${result.retrieval_ms ?? 0} ms`} />
              <KeyValue label="rerank" value={`${result.rerank_ms ?? 0} ms`} />
              <KeyValue label="total" value={`${result.total_ms ?? 0} ms`} />
              <KeyValue label="chunk pool" value={result.candidate_pool ?? "—"} />
              <KeyValue label="results" value={result.result_count ?? ranking.length} />
            </div>
          </div>

          <div className="flex-1 space-y-2 p-3">
            <div className="kf-label">Ranking{reranker ? ` · position before → after ${reranker}` : ""}</div>
            {!ranking.length ? (
              <p className="text-[11.5px] text-muted-foreground">This variant returned no passages.</p>
            ) : (
              ranking.map((row) => (
                <article key={row.chunk_id} className="rounded-lg border border-border bg-card p-2.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="flex h-4 min-w-4 items-center justify-center rounded bg-foreground px-1 font-mono text-[9.5px] text-background">
                      {row.rank}
                    </span>
                    <span className="truncate text-[11.5px] font-medium text-foreground">{row.document_name}</span>
                    {row.page != null ? <Chip>p.{row.page}</Chip> : null}
                    {row.section ? <Chip>{String(row.section).slice(0, 22)}</Chip> : null}
                    <span className="ml-auto">{row.reranked ? <RankChange before={row.original_rank} after={row.new_rank} /> : null}</span>
                  </div>
                  <ScoreBar className="mt-1.5" value={row.rerank_score ?? row.score ?? 0} tone="bg-primary/60" />
                  <div className="mt-1 flex flex-wrap gap-2 font-mono text-[9px] text-muted-foreground">
                    <span>retrieval score {fixed(row.score, 3)}</span>
                    {row.rerank_score != null ? <span>rerank score {fixed(row.rerank_score, 3)}</span> : null}
                    <span>chunk #{row.chunk_index}</span>
                  </div>
                </article>
              ))
            )}
            <p className="text-[10px] text-muted-foreground">Passage text is not stored in experiment results; chunk numbers match the knowledge base chunk list.</p>
          </div>
        </>
      )}
    </article>
  );
}
