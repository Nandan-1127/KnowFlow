// TanStack Query hooks for knowledge bases, documents, uploads, chunks and the embedding job.
// Polling: documents while one is queued/processing, the KB while `embedding_target` is set (useStatusPolling).
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { compactBody } from "../adapters";
import { createDocument, deleteDocument, listDocuments, previewChunking, reprocessDocument } from "../documents";
import { createKnowledgeBase, deleteKnowledgeBase, getKnowledgeBase, listChunks, listKnowledgeBases, startEmbedding, updateKnowledgeBase } from "../knowledgeBases";
import { uploadFile } from "../fileUploads";
import { queryKeys } from "../queryKeys";
import type { DocumentRow, KnowledgeBase, Schemas } from "../types";
import { useStatusPolling } from "./useStatusPolling";

export const useKnowledgeBases = (workspaceId: string) =>
  useStatusPolling({
    queryKey: queryKeys.knowledgeBases.list(workspaceId),
    queryFn: () => listKnowledgeBases(workspaceId),
    enabled: Boolean(workspaceId),
    staleTime: 0,
    isPending: (rows: KnowledgeBase[] | undefined) => Boolean(rows?.some((kb) => kb.embedding_target)),
  });

/** Polls while `embedding_target` is set (a re-embedding job is running). */
export const useKnowledgeBase = (kbId: string) =>
  useStatusPolling({ queryKey: queryKeys.knowledgeBases.detail(kbId), queryFn: () => getKnowledgeBase(kbId), enabled: Boolean(kbId), staleTime: 0 });

/** Polls while any document is queued or processing. */
export const useDocuments = (kbId: string) =>
  useStatusPolling({ queryKey: queryKeys.documents.list(kbId), queryFn: () => listDocuments(kbId), enabled: Boolean(kbId), staleTime: 0 });

export const useChunks = (kbId: string, params: { document_id?: string; limit?: number; offset?: number }) =>
  useQuery({
    queryKey: queryKeys.knowledgeBases.chunks(kbId, params),
    queryFn: () => listChunks(kbId, compactBody(params)),
    enabled: Boolean(kbId),
    placeholderData: keepPreviousData,
  });

/** Everything about one KB can change after an upload, a delete or a re-embed, so the whole family is refreshed. */
function useRefreshKnowledge() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.knowledgeBases.all }),
      queryClient.invalidateQueries({ queryKey: queryKeys.documents.all }),
      queryClient.invalidateQueries({ queryKey: queryKeys.workspaces.all }),
    ]);
}

export function useCreateKnowledgeBase() {
  const refresh = useRefreshKnowledge();
  return useMutation({ mutationFn: (body: Schemas["KnowledgeBaseCreate"]) => createKnowledgeBase(body), meta: { silent: true }, onSuccess: refresh });
}

export function useUpdateKnowledgeBase(kbId: string) {
  const refresh = useRefreshKnowledge();
  return useMutation({
    mutationFn: (body: Schemas["KnowledgeBaseUpdate"]) => updateKnowledgeBase(kbId, compactBody(body)),
    meta: { silent: true },
    onSuccess: refresh,
  });
}

export function useDeleteKnowledgeBase() {
  const refresh = useRefreshKnowledge();
  return useMutation({ mutationFn: (kbId: string) => deleteKnowledgeBase(kbId), onSuccess: refresh });
}

/** POST /knowledge-bases/{id}/embeddings (202). The KB row comes back with `embedding_target` set; the detail query then polls. */
export function useStartEmbedding(kbId: string) {
  const refresh = useRefreshKnowledge();
  return useMutation({ mutationFn: (model: Schemas["EmbeddingJobCreate"]["model"]) => startEmbedding(kbId, { model }), meta: { silent: true }, onSuccess: refresh });
}

/** POST /uploads, then POST /knowledge-bases/{id}/documents with the returned id. Resolves with the queued document row. */
export function useUploadDocument(kbId: string) {
  const refresh = useRefreshKnowledge();
  return useMutation({
    mutationFn: async (file: File): Promise<DocumentRow> => {
      const upload = await uploadFile(file);
      return createDocument(kbId, { file_id: upload.id });
    },
    meta: { silent: true },
    onSettled: refresh,
  });
}

export function usePasteDocument(kbId: string) {
  const refresh = useRefreshKnowledge();
  return useMutation({
    mutationFn: (values: { name?: string; text: string }) => createDocument(kbId, compactBody({ file_type: "paste" as const, name: values.name, text: values.text }) as Schemas["DocumentCreate"]),
    meta: { silent: true },
    onSettled: refresh,
  });
}

export function useReprocessDocument() {
  const refresh = useRefreshKnowledge();
  return useMutation({ mutationFn: (documentId: string) => reprocessDocument(documentId), meta: { silent: true }, onSettled: refresh });
}

export function useDeleteDocument() {
  const refresh = useRefreshKnowledge();
  return useMutation({ mutationFn: (documentId: string) => deleteDocument(documentId), meta: { silent: true }, onSuccess: refresh });
}

/** Nothing is saved by a preview. One call per config (the backend takes one config per request). */
export const useChunkPreview = () =>
  useMutation({
    mutationFn: ({ documentId, configs }: { documentId: string; configs: Schemas["ChunkPreviewRequest"][] }) =>
      Promise.all(configs.map((config) => previewChunking(documentId, config))),
    meta: { silent: true },
  });
