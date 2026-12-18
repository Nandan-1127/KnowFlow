import { call } from "./typed";
import type { Schemas } from "./types";

export const listConversations = (workspaceId: string) =>
  call("get", "/workspaces/{workspace_id}/conversations", { path: { workspace_id: workspaceId } });

export const createConversation = (body: Schemas["ConversationCreate"]) => call("post", "/conversations", { body });

export const getConversation = (conversationId: string) =>
  call("get", "/conversations/{conversation_id}", { path: { conversation_id: conversationId } });

export const deleteConversation = (conversationId: string) =>
  call("delete", "/conversations/{conversation_id}", { path: { conversation_id: conversationId } });

/** Synchronous and slow: the answer is generated before this returns. */
export const sendMessage = (conversationId: string, body: Schemas["MessageCreate"], signal?: AbortSignal) =>
  call("post", "/conversations/{conversation_id}/messages", { path: { conversation_id: conversationId }, body, signal });
