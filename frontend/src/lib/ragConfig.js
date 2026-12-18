export const CHUNKING_OPTIONS = [
  {
    id: "fixed",
    label: "Fixed-size",
    blurb: "Cuts the text every N characters. Fast and predictable, but it can split a sentence in half.",
  },
  {
    id: "recursive",
    label: "Recursive character",
    blurb: "Splits on paragraphs, then sentences, then characters. The safest default for notes.",
  },
  {
    id: "structure",
    label: "Structure-aware",
    blurb: "Follows headings and numbered sections, so each chunk stays inside one topic.",
  },
];

export const EMBEDDING_OPTIONS = [
  {
    id: "semantic-bge",
    label: "Semantic · BGE",
    dims: 384,
    family: "semantic",
    blurb: "bge-small-en-v1.5, a neural model run locally. Needs the optional ml package.",
  },
  {
    id: "semantic-minilm",
    label: "Semantic · MiniLM",
    dims: 384,
    family: "semantic",
    blurb: "all-MiniLM-L6-v2, a neural model run locally. Needs the optional ml package.",
  },
  {
    id: "hashed-128",
    label: "Hashed baseline (hashed-128)",
    dims: 128,
    family: "hashed",
    blurb: "Plain token hashing with no semantic smoothing. Use it as the control group.",
  },
];

export const RETRIEVAL_OPTIONS = [
  { id: "dense", label: "Dense", blurb: "Cosine similarity between query and chunk embeddings." },
  { id: "bm25", label: "BM25", blurb: "Keyword scoring with term frequency and length normalisation." },
  { id: "hybrid", label: "Hybrid", blurb: "Weighted blend of dense and BM25 scores." },
  { id: "rrf", label: "RRF fusion", blurb: "Reciprocal rank fusion of the dense and BM25 rankings." },
];

export const RERANK_OPTIONS = [
  { id: "none", label: "Off", blurb: "No reranking: results keep the retrieval order." },
  { id: "heuristic-rerank", label: "Heuristic (lexical)", blurb: "Word-overlap re-scoring. Fast, not a neural model." },
  {
    id: "cross-encoder",
    label: "Cross-encoder (neural)",
    blurb: "A real neural model (cross-encoder/ms-marco-MiniLM-L-6-v2). Needs the optional ml package.",
  },
];
export const CROSS_ENCODER_UNAVAILABLE = "needs the optional ml package; see setup";
export const CROSS_ENCODER_NOTE = "The model (about 90 MB) downloads on first use, and runs get slower.";

/** Older saved configs used a boolean: true is heuristic-rerank, false is none. Anything else is kept as is. */
export function normaliseRerank(value) {
  if (value === true || value === undefined || value === null) return "heuristic-rerank";
  if (value === false) return "none";
  return value;
}

export function rerankWord(value) {
  const mode = normaliseRerank(value);
  return mode === "none" ? "no rerank" : mode === "cross-encoder" ? "rerank (cross-encoder)" : "rerank (heuristic)";
}

export const DEFAULT_CONFIG = {
  embedding_model: "semantic-minilm",
  retrieval_method: "hybrid",
  top_k: 6,
  rerank: "heuristic-rerank",
  rerank_top_k: 5,
  max_retries: 2,
  query_transform: true,
  filters: { document_ids: [], section: "", page_min: null, page_max: null },
};

export const DEFAULT_KB_CONFIG = {
  chunking_strategy: "recursive",
  chunk_size: 800,
  chunk_overlap: 120,
  embedding_model: "hashed-128", // works on a fresh install; the semantic models need the ml package
};

/** Short chips for the active retrieval filters; empty when nothing is filtered. */
export function filterLabels(filters = {}) {
  const out = [];
  const count = filters.document_ids?.length || 0;
  if (count) out.push(`filter: ${count} document${count === 1 ? "" : "s"}`);
  if (filters.section?.trim()) out.push(`filter: section contains “${filters.section.trim()}”`);
  const { page_min: from, page_max: to } = filters;
  if (from && to) out.push(`filter: pages ${from}–${to}`);
  else if (from) out.push(`filter: page ${from} onwards`);
  else if (to) out.push(`filter: up to page ${to}`);
  return out;
}

export function labelFor(list, id) {
  return list.find((item) => item.id === id)?.label || id;
}

export function mergeConfig(base, patch) {
  const merged = {
    ...DEFAULT_CONFIG,
    ...(base || {}),
    ...(patch || {}),
    filters: { ...DEFAULT_CONFIG.filters, ...((base || {}).filters || {}), ...((patch || {}).filters || {}) },
  };
  return { ...merged, rerank: normaliseRerank(merged.rerank) };
}

export function configLabel(config = {}) {
  return [
    labelFor(EMBEDDING_OPTIONS, config.embedding_model),
    labelFor(RETRIEVAL_OPTIONS, config.retrieval_method),
    rerankWord(config.rerank),
  ].join(" · ");
}