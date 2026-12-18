import { call } from "./typed";
import type { Schemas } from "./types";

export const listDocuments = (kbId: string) => call("get", "/knowledge-bases/{kb_id}/documents", { path: { kb_id: kbId } });

/** 201 with status "queued"; extraction and chunking run in the background. Poll listDocuments. */
export const createDocument = (kbId: string, body: Schemas["DocumentCreate"]) =>
  call("post", "/knowledge-bases/{kb_id}/documents", { path: { kb_id: kbId }, body });

/** 202. Uses the knowledge base's own chunking settings; there is no request body. */
export const reprocessDocument = (documentId: string) =>
  call("post", "/documents/{document_id}/reprocess", { path: { document_id: documentId } });

export const previewChunking = (documentId: string, body: Schemas["ChunkPreviewRequest"]) =>
  call("post", "/documents/{document_id}/chunk-preview", { path: { document_id: documentId }, body });

export const deleteDocument = (documentId: string) =>
  call("delete", "/documents/{document_id}", { path: { document_id: documentId } });
