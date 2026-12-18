// TanStack Query hooks for the Assistant: conversations, one conversation with its messages, sending a message,
// and the trace behind an answer. Nothing here polls: POST /messages is synchronous and returns the finished answer.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createConversation, deleteConversation, getConversation, listConversations, sendMessage } from "../conversations";
import { queryKeys } from "../queryKeys";
import { getTrace } from "../traces";
import type { Schemas } from "../types";

export const useConversations = (workspaceId: string) =>
  useQuery({
    queryKey: queryKeys.conversations.list(workspaceId),
    queryFn: () => listConversations(workspaceId),
    enabled: Boolean(workspaceId),
    staleTime: 0,
  });

export const useConversation = (conversationId: string) =>
  useQuery({
    queryKey: queryKeys.conversations.detail(conversationId),
    queryFn: () => getConversation(conversationId),
    enabled: Boolean(conversationId),
    staleTime: 0,
  });

/** The create screen shows its own error text, so the global toast is off. */
export function useCreateConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ConversationCreate"]) => createConversation(body),
    meta: { silent: true },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.conversations.all }),
  });
}

export function useDeleteConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (conversationId: string) => deleteConversation(conversationId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.conversations.all }),
  });
}

/**
 * POST /conversations/{id}/messages. The server stores the question BEFORE it answers, so after a failure the
 * question is already in the conversation: the detail is refetched either way. The screen shows the error itself.
 */
export function useSendMessage(conversationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["MessageCreate"]) => sendMessage(conversationId, body),
    meta: { silent: true },
    onSuccess: (result) => {
      queryClient.setQueryData<Schemas["ConversationDetail"]>(queryKeys.conversations.detail(conversationId), (previous) => {
        if (!previous) return previous;
        const known = new Set(previous.messages.map((message) => message.id));
        const added = [result.user_message, result.assistant_message].filter((message) => !known.has(message.id));
        return { ...previous, messages: [...previous.messages, ...added] };
      });
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.conversations.all });
      void queryClient.invalidateQueries({ queryKey: queryKeys.traces.all });
    },
  });
}

/** GET /traces/{id}: the only place the backend records `llm_used`, `llm_fallback_reason` and the model names. */
export const useTrace = (traceId: string | null | undefined) =>
  useQuery({
    queryKey: queryKeys.traces.detail(traceId ?? ""),
    queryFn: () => getTrace(traceId as string),
    enabled: Boolean(traceId),
    staleTime: 60_000,
    meta: { silent: true },
  });
