import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { MessageSquarePlus, MessagesSquare, Trash2, ArrowRight } from "lucide-react";
import PageHeader from "@/components/PageHeader";
import EmptyState from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/kf/Primitives";
import {
  useConversations,
  useCreateConversation,
  useDeleteConversation,
  useKnowledgeBases,
} from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { useWorkspace } from "@/lib/WorkspaceContext";
import { formatDate } from "@/lib/format";

export const Route = createFileRoute("/_authed/assistant/")({ component: AssistantPage });

function AssistantPage() {
  const { workspaceId } = useWorkspace();
  const navigate = useNavigate();
  const [knowledgeBaseId, setKnowledgeBaseId] = useState("");
  const [formError, setFormError] = useState("");

  const conversations = useConversations(workspaceId);
  const bases = useKnowledgeBases(workspaceId);
  const createMutation = useCreateConversation();
  const deleteMutation = useDeleteConversation();
  const busy = createMutation.isPending;

  const start = async () => {
    const kbId = knowledgeBaseId || bases.data?.[0]?.id;
    if (!kbId || !workspaceId) return;
    setFormError("");
    try {
      const conversation = await createMutation.mutateAsync({
        workspace_id: workspaceId,
        knowledge_base_id: kbId,
        title: "New conversation",
      });
      navigate({ to: "/assistant/$conversationId", params: { conversationId: conversation.id } });
    } catch (error) {
      setFormError(errorMessage(error, "Could not start the conversation."));
    }
  };

  const remove = (event, conversation) => {
    event.preventDefault();
    event.stopPropagation();
    if (!window.confirm(`Delete "${conversation.title || "this conversation"}" and its messages?`)) return;
    deleteMutation.mutate(conversation.id);
  };

  const readyBases = (bases.data || []).filter((base) => (base.chunk_count || 0) > 0);
  const listError = conversations.isError ? errorMessage(conversations.error, "Could not load conversations.") : "";

  return (
    <div>
      <PageHeader
        eyebrow="Grounded answers"
        title="Assistant"
        description="Ask questions against one knowledge base. Each answer exposes its citations, the rewritten query, the routing decision and the retrieved passages."
      />

      <div className="grid gap-3 lg:grid-cols-[1.4fr_1fr]">
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-heading text-[13.5px] font-semibold text-foreground">Conversations</h2>
            <span className="font-mono text-[10px] text-muted-foreground">{conversations.data?.length ?? 0} total</span>
          </div>

          {conversations.isPending ? (
            <div className="h-24 animate-pulse rounded-xl border border-border bg-muted/40" />
          ) : listError ? (
            <p className="rounded-lg border border-dashed border-destructive/40 p-3 text-[11.5px] text-destructive">
              {listError}{" "}
              <button type="button" className="underline" onClick={() => conversations.refetch()}>
                Try again
              </button>
            </p>
          ) : !conversations.data?.length ? (
            <EmptyState
              icon={MessagesSquare}
              title="No conversations yet"
              description="Start one on the right, then ask a question about your course notes."
            />
          ) : (
            <div className="kf-panel divide-y divide-border">
              {conversations.data.map((conversation) => (
                <Link
                  key={conversation.id}
                  to="/assistant/$conversationId"
                  params={{ conversationId: conversation.id }}
                  className="group flex items-center gap-3 p-3 transition hover:bg-muted/40"
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12.5px] font-medium text-foreground">{conversation.title || "Untitled conversation"}</div>
                    <div className="mt-1 flex items-center gap-2 font-mono text-[10px] text-muted-foreground">
                      <span>{conversation.message_count || 0} messages</span>
                      <span>·</span>
                      <span>{formatDate(conversation.last_message_at || conversation.updated_date)}</span>
                    </div>
                  </div>
                  <Chip>{conversation.config?.retrieval_method || "hybrid"}</Chip>
                  <button
                    type="button"
                    onClick={(event) => remove(event, conversation)}
                    disabled={deleteMutation.isPending}
                    aria-label="Delete conversation"
                    className="text-muted-foreground opacity-0 transition hover:text-destructive group-hover:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                  <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" />
                </Link>
              ))}
            </div>
          )}
        </section>

        <section className="kf-panel h-fit p-4">
          <h2 className="font-heading text-[13.5px] font-semibold text-foreground">New conversation</h2>
          <p className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">
            Pick the knowledge base to ground the answers in. You can change retrieval settings inside the chat.
          </p>

          {!readyBases.length ? (
            <div className="mt-3 rounded-lg border border-dashed border-border p-3">
              <p className="text-[11.5px] leading-relaxed text-muted-foreground">
                {bases.isPending
                  ? "Loading knowledge bases…"
                  : bases.isError
                    ? `Could not load knowledge bases: ${errorMessage(bases.error)}`
                    : "No indexed knowledge base yet. Upload a document first."}
              </p>
              <Button asChild size="sm" variant="outline" className="mt-2">
                <Link to="/knowledge-bases">Go to knowledge bases</Link>
              </Button>
            </div>
          ) : (
            <div className="mt-3 space-y-2">
              <select
                className="kf-select"
                value={knowledgeBaseId || readyBases[0]?.id}
                onChange={(event) => setKnowledgeBaseId(event.target.value)}
              >
                {readyBases.map((base) => (
                  <option key={base.id} value={base.id}>
                    {base.name} · {base.chunk_count} chunks · {base.embedding_model}
                  </option>
                ))}
              </select>
              <Button size="sm" className="w-full" data-testid="assistant-start" onClick={start} disabled={busy}>
                <MessageSquarePlus className="mr-1.5 h-3.5 w-3.5" />
                {busy ? "Starting…" : "Start conversation"}
              </Button>
              {formError ? <p className="text-[11.5px] text-destructive">{formError}</p> : null}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}