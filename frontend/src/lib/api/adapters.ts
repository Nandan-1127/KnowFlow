// The only place that maps new backend shapes to the shapes the screens still expect.
// Pure functions, no network. Hooks and screens import them.
import { ApiError } from "./client";
import type { DocumentRow, KnowledgeBase, Schemas } from "./types";

type Defined<T> = { [K in keyof T]?: Exclude<T[K], null | undefined> };

/** b2: request models forbid unknown fields and PATCH rejects explicit nulls. Drops null and undefined. */
export const compactBody = <T extends object>(values: T): Defined<T> =>
  Object.fromEntries(Object.entries(values).filter(([, value]) => value !== null && value !== undefined)) as Defined<T>;

/** b3, b4: getKnowledgeBase was { kb, documents }; listDocuments was { documents }. */
export const withDocuments = (kb: KnowledgeBase, documents: DocumentRow[]) => ({ kb, documents });
export const documentsEnvelope = (documents: DocumentRow[]) => ({ documents });

/** b5: askQuestion was { userMessage, assistantMessage, trace_id }. */
export const exchangeToLegacy = (exchange: Schemas["MessageExchange"]) => ({
  userMessage: exchange.user_message,
  assistantMessage: exchange.assistant_message,
  trace_id: exchange.trace_id,
});

/** b6: every delete returned { ok: true }. */
export const okResult = () => ({ ok: true as const });

/** b7: uploadFile returned { file_uri }; the backend id is what createDocument wants as file_id. */
export const uploadToLegacy = (upload: Schemas["UploadOut"]) => ({ file_uri: upload.id });
export const toDocumentBody = (args: { fileUri?: string; name?: string; text?: string }): Schemas["DocumentCreate"] =>
  compactBody({ file_id: args.fileUri, name: args.name, text: args.text }) as Schemas["DocumentCreate"];

/** b10: one preview call per config; the screen reads `variants` only. Field-level mapping happens in 11c with a real response. */
export const variantsEnvelope = (previews: Schemas["ChunkPreview"][]) => ({ variants: previews });

/** b12: getWorkspaceStats was flat. The counts are spread to the old keys; avg_latency and recent_* pass through. */
export const statsToLegacy = (stats: Schemas["WorkspaceStats"]) => ({ ...stats, ...stats.counts });

/** b14: runExperiment sent `configs`; the backend field is `variants` (2 to 4). */
export const toExperimentBody = (args: {
  workspaceId: string;
  kbId: string;
  name?: string;
  query: string;
  configs: Schemas["VariantIn"][];
}): Schemas["ExperimentCreate"] => ({
  workspace_id: args.workspaceId,
  knowledge_base_id: args.kbId,
  name: args.name || undefined,
  query: args.query,
  variants: args.configs,
});

/** b16: runEvaluation sent { config, llmEval }; the backend body is { name?, config?, llm_eval }. */
export const toRunBody = (args: { name?: string; config?: Schemas["RagConfig"]; llmEval?: boolean }): Schemas["RunCreate"] =>
  compactBody({ name: args.name, config: args.config, llm_eval: args.llmEval ?? false }) as Schemas["RunCreate"];

/** b18: a malformed id in a path is a 422, an unknown or foreign one a 404. Both mean "no longer exists" on screen. */
export const isNotFound = (error: unknown): boolean => error instanceof ApiError && (error.status === 404 || error.status === 422);

/** 13b: rerank is "none" | "heuristic-rerank" | "cross-encoder". Older saved configs used a boolean (true = heuristic-rerank). */
export const toRerank = (value: unknown): Schemas["RagConfig"]["rerank"] =>
  value === false ? "none" : value === "none" || value === "cross-encoder" ? value : "heuristic-rerank";

/** b14 (11e): one variant as the backend wants it. Only VariantIn fields are sent (the model forbids extras); null chunking fields are dropped. */
export const toVariantBody = (variant: Schemas["VariantIn"]): Schemas["VariantIn"] => ({
  embedding_model: variant.embedding_model,
  retrieval_method: variant.retrieval_method,
  top_k: variant.top_k,
  rerank: toRerank(variant.rerank),
  rerank_top_k: variant.rerank_top_k,
  max_retries: variant.max_retries,
  query_transform: variant.query_transform !== false,
  filters: {
    document_ids: variant.filters?.document_ids ?? [],
    section: variant.filters?.section ?? "",
    page_min: variant.filters?.page_min ?? null,
    page_max: variant.filters?.page_max ?? null,
  },
  ...compactBody({
    chunking_strategy: variant.chunking_strategy,
    chunk_size: variant.chunk_size,
    chunk_overlap: variant.chunk_overlap,
  }),
});

/** b16 (11e): the run config as RagConfig (the model forbids extras). The embedding model is the knowledge base's: a different one is a 422. */
export const toRagConfigBody = (config: Schemas["RagConfig"], embeddingModel?: Schemas["RagConfig"]["embedding_model"]): Schemas["RagConfig"] => ({
  embedding_model: embeddingModel ?? config.embedding_model,
  retrieval_method: config.retrieval_method,
  top_k: config.top_k,
  rerank: toRerank(config.rerank),
  rerank_top_k: config.rerank_top_k,
  max_retries: config.max_retries,
  query_transform: config.query_transform !== false,
  filters: {
    document_ids: config.filters?.document_ids ?? [],
    section: config.filters?.section ?? "",
    page_min: config.filters?.page_min ?? null,
    page_max: config.filters?.page_max ?? null,
  },
});
