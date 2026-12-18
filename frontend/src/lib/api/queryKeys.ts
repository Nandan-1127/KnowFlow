// One place for every TanStack Query key. Each resource has an `all` root so one invalidate clears the whole family.
import type { TraceFilters } from "./traces";

export const queryKeys = {
  workspaces: {
    all: ["workspaces"] as const,
    list: () => ["workspaces", "list"] as const,
    stats: (workspaceId: string) => ["workspaces", "stats", workspaceId] as const,
  },
  knowledgeBases: {
    all: ["knowledge-bases"] as const,
    list: (workspaceId: string) => ["knowledge-bases", "list", workspaceId] as const,
    detail: (kbId: string) => ["knowledge-bases", "detail", kbId] as const,
    chunks: (kbId: string, params: { document_id?: string; limit?: number; offset?: number } = {}) =>
      ["knowledge-bases", "chunks", kbId, params] as const,
  },
  documents: {
    all: ["documents"] as const,
    list: (kbId: string) => ["documents", "list", kbId] as const,
  },
  conversations: {
    all: ["conversations"] as const,
    list: (workspaceId: string) => ["conversations", "list", workspaceId] as const,
    detail: (conversationId: string) => ["conversations", "detail", conversationId] as const,
  },
  experiments: {
    all: ["experiments"] as const,
    list: (workspaceId: string) => ["experiments", "list", workspaceId] as const,
    detail: (experimentId: string) => ["experiments", "detail", experimentId] as const,
  },
  datasets: {
    all: ["datasets"] as const,
    list: (workspaceId: string) => ["datasets", "list", workspaceId] as const,
    detail: (datasetId: string) => ["datasets", "detail", datasetId] as const,
  },
  capabilities: {
    all: ["capabilities"] as const,
  },
  traces: {
    all: ["traces"] as const,
    list: (workspaceId: string, filters: TraceFilters = {}) => ["traces", "list", workspaceId, filters] as const,
    stats: (workspaceId: string) => ["traces", "stats", workspaceId] as const,
    detail: (traceId: string) => ["traces", "detail", traceId] as const,
  },
};
