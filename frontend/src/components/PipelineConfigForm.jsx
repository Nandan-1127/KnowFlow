import { EMBEDDING_OPTIONS, RETRIEVAL_OPTIONS, CHUNKING_OPTIONS } from "@/lib/ragConfig";
import { Field, Toggle } from "@/components/kf/Primitives";
import RerankSelect from "@/components/RerankSelect";
import EmbeddingOptions from "@/components/EmbeddingOptions";
import FiltersField from "@/components/FiltersField";

export default function PipelineConfigForm({
  value,
  onChange,
  kbId = "", // the knowledge base whose documents the filters list
  showChunking = false,
  compact = false,
  // Optional, used by the Assistant. Defaults keep the Studio and Evaluation copy unchanged.
  lockedEmbedding = null, // { model, note }: the backend uses the knowledge base's embedding model, not this field
  rerankLabel = "Reranking",
  rerankHint = "Re-scores the retrieved passages before the answer stage. Results show which reranker ran.",
  rerankNote = null,
}) {
  const patch = (changes) => onChange({ ...value, ...changes });
  const retrieval = RETRIEVAL_OPTIONS.find((option) => option.id === value.retrieval_method);
  const embedding = EMBEDDING_OPTIONS.find((option) => option.id === value.embedding_model);

  return (
    <div className={compact ? "space-y-2.5" : "space-y-3"}>
      <div className={compact ? "grid gap-2.5 sm:grid-cols-2" : "grid gap-3 sm:grid-cols-2"}>
        <Field label="Embedding" hint={lockedEmbedding ? lockedEmbedding.note : compact ? null : embedding?.blurb}>
          <select
            className="kf-select"
            value={lockedEmbedding ? lockedEmbedding.model : value.embedding_model}
            disabled={Boolean(lockedEmbedding)}
            onChange={(event) => patch({ embedding_model: event.target.value })}
          >
            <EmbeddingOptions />
          </select>
        </Field>
        <Field label="Retrieval" hint={compact ? null : retrieval?.blurb}>
          <select
            className="kf-select"
            value={value.retrieval_method}
            onChange={(event) => patch({ retrieval_method: event.target.value })}
          >
            {RETRIEVAL_OPTIONS.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label}
              </option>
            ))}
          </select>
        </Field>
      </div>

      <div className={compact ? "grid gap-2.5 sm:grid-cols-2" : "grid gap-3 sm:grid-cols-2"}>
        <Field label="Top K" hint={compact ? null : "How many passages the answer stage sees."}>
          <input
            type="number"
            min={1}
            max={20}
            className="kf-input"
            value={value.top_k}
            onChange={(event) => patch({ top_k: Math.max(1, Math.min(20, Number(event.target.value) || 1)) })}
          />
        </Field>
        <Field label="Max retries" hint={compact ? null : "Bounded retries when evidence is insufficient."}>
          <input
            type="number"
            min={0}
            max={4}
            className="kf-input"
            value={value.max_retries}
            onChange={(event) => patch({ max_retries: Math.max(0, Math.min(4, Number(event.target.value) || 0)) })}
          />
        </Field>
      </div>

      <div className="grid gap-2">
        <RerankSelect
          value={value.rerank}
          onChange={(next) => patch({ rerank: next })}
          label={rerankLabel}
          hint={rerankHint}
          note={rerankNote}
          compact={compact}
        />
        <Toggle
          checked={value.query_transform !== false}
          onChange={(next) => patch({ query_transform: next })}
          label="Query intelligence"
          hint={compact ? null : "Rewriting, decomposition and routing for this query."}
        />
      </div>

      {kbId ? <FiltersField kbId={kbId} value={value.filters} onChange={(filters) => patch({ filters })} /> : null}

      {showChunking ? (
        <div className="grid gap-2.5 sm:grid-cols-3">
          <Field label="Chunking">
            <select
              className="kf-select"
              value={value.chunking_strategy || "recursive"}
              onChange={(event) => patch({ chunking_strategy: event.target.value })}
            >
              {CHUNKING_OPTIONS.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Chunk size">
            <input
              type="number"
              min={200}
              max={4000}
              step={50}
              className="kf-input"
              value={value.chunk_size || 800}
              onChange={(event) => patch({ chunk_size: Number(event.target.value) || 800 })}
            />
          </Field>
          <Field label="Overlap">
            <input
              type="number"
              min={0}
              max={600}
              step={10}
              className="kf-input"
              value={value.chunk_overlap ?? 120}
              onChange={(event) => patch({ chunk_overlap: Number(event.target.value) || 0 })}
            />
          </Field>
        </div>
      ) : null}
    </div>
  );
}