import { call } from "./typed";
import type { Schemas } from "./types";

export const listKnowledgeBases = (workspaceId: string) =>
  call("get", "/workspaces/{workspace_id}/knowledge-bases", { path: { workspace_id: workspaceId } });

export const createKnowledgeBase = (body: Schemas["KnowledgeBaseCreate"]) => call("post", "/knowledge-bases", { body });

export const getKnowledgeBase = (kbId: string) => call("get", "/knowledge-bases/{kb_id}", { path: { kb_id: kbId } });

export const updateKnowledgeBase = (kbId: string, body: Schemas["KnowledgeBaseUpdate"]) =>
  call("patch", "/knowledge-bases/{kb_id}", { path: { kb_id: kbId }, body });

export const deleteKnowledgeBase = (kbId: string) => call("delete", "/knowledge-bases/{kb_id}", { path: { kb_id: kbId } });

/** Starts the background re-embedding job (202). Poll getKnowledgeBase: `embedding_target` is set while it runs. */
export const startEmbedding = (kbId: string, body: Schemas["EmbeddingJobCreate"]) =>
  call("post", "/knowledge-bases/{kb_id}/embeddings", { path: { kb_id: kbId }, body });

export const listChunks = (kbId: string, query: { document_id?: string; limit?: number; offset?: number } = {}) =>
  call("get", "/knowledge-bases/{kb_id}/chunks", { path: { kb_id: kbId }, query });
