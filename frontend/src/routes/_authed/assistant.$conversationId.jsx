import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Loader2, Send, SlidersHorizontal } from "lucide-react";
import MessageThread from "@/components/assistant/MessageThread";
import InspectorPanel from "@/components/assistant/InspectorPanel";
import PipelineConfigForm from "@/components/PipelineConfigForm";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/kf/Primitives";
import { ApiError } from "@/lib/api/client";
import { useConversation, useSendMessage } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { DEFAULT_CONFIG, mergeConfig, normaliseRerank, filterLabels } from "@/lib/ragConfig";

export const Route = createFileRoute("/_authed/assistant/$conversationId")({ component: ConversationPage });

// The backend rejects unknown keys (RagConfig is extra="forbid"), so only its fields are sent. The embedding model is
// always the knowledge base's: the backend overwrites whatever is sent, so the form shows it as fixed.
function toRagConfig(config, kb) {
  return {
    embedding_model: kb?.embedding_model || config.embedding_model,
    retrieval_method: config.retrieval_method,
    top_k: config.top_k,
    rerank: normaliseRerank(config.rerank),
    rerank_top_k: config.rerank_top_k,
    max_retries: config.max_retries,
    query_transform: config.query_transform !== false,
    filters: {
      document_ids: config.filters?.document_ids || [],
      section: config.filters?.section || "",
      page_min: config.filters?.page_min ?? null,
      page_max: config.filters?.page_max ?? null,
    },
  };
}

function ConversationPage() {
  const { conversationId } = Route.useParams();
  const { data, isPending, isError, error, refetch } = useConversation(conversationId);
  const sendMutation = useSendMessage(conversationId);

  const [config, setConfig] = useState(DEFAULT_CONFIG);
  const [selectedId, setSelectedId] = useState(null);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState("");
  const [showSettings, setShowSettings] = useState(false);
  const [sendError, setSendError] = useState("");
  const startedFor = useRef("");

  const messages = data?.messages || [];
  const kb = data?.kb || null;

  // Load the stored config once per conversation; later refetches must not overwrite unsent edits in the form.
  useEffect(() => {
    if (!data?.conversation || startedFor.current === conversationId) return;
    startedFor.current = conversationId;
    setConfig(mergeConfig(DEFAULT_CONFIG, data.conversation.config));
    setSelectedId(null);
    setSendError("");
  }, [data, conversationId]);

  const latest = useMemo(
    () =>
      messages.find((message) => message.id === selectedId) ||
      [...messages].reverse().find((message) => message.role === "assistant") ||
      null,
    [messages, selectedId]
  );

  const send = async () => {
    const question = input.trim();
    if (!question || sendMutation.isPending) return;
    setPending(question); // optimistic: shown at once, below the stored messages
    setInput("");
    setSendError("");
    try {
      const result = await sendMutation.mutateAsync({ question, config: toRagConfig(config, kb) });
      setSelectedId(result.assistant_message.id);
    } catch (failure) {
      setInput((current) => current || question); // keep the typed question
      setSendError(errorMessage(failure, "The answer could not be generated."));
    } finally {
      setPending("");
    }
  };

  if (isPending) return <div className="h-48 animate-pulse rounded-xl border border-border bg-muted/40" />;
  if (isError) {
    const gone = error instanceof ApiError && error.status === 404;
    return (
      <div className="space-y-2">
        <p className="text-[13px] text-muted-foreground">
          {gone ? "This conversation no longer exists." : `Could not load this conversation: ${errorMessage(error)}`}
        </p>
        {gone ? null : (
          <Button size="sm" variant="outline" onClick={() => refetch()}>
            Try again
          </Button>
        )}
        <div>
          <Link to="/assistant" className="text-[11.5px] text-primary hover:underline">
            All conversations
          </Link>
        </div>
      </div>
    );
  }

  const running = sendMutation.isPending;

  return (
    <div>
      <Link
        to="/assistant"
        className="mb-4 inline-flex items-center gap-1 text-[11.5px] text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="h-3 w-3" /> All conversations
      </Link>

      <div className="mb-3 flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
        <div className="min-w-0">
          <h1 className="truncate font-heading text-[1.25rem] font-semibold tracking-tight text-foreground">
            {data.conversation.title || "Untitled conversation"}
          </h1>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <Chip tone="primary">{kb?.name || "knowledge base"}</Chip>
            {kb ? <Chip>embedding: {kb.embedding_model}</Chip> : null}
            <Chip>{config.retrieval_method}</Chip>
            <Chip>rerank setting: {normaliseRerank(config.rerank)}</Chip>
            <Chip>top {config.top_k}</Chip>
            {filterLabels(config.filters).map((label) => (
              <Chip key={label} tone="primary">{label}</Chip>
            ))}
            <Chip>{kb?.chunk_count ?? 0} chunks</Chip>
          </div>
        </div>
        <Button size="sm" variant="outline" onClick={() => setShowSettings((value) => !value)}>
          <SlidersHorizontal className="mr-1.5 h-3.5 w-3.5" /> Pipeline settings
        </Button>
      </div>

      {showSettings ? (
        <div className="kf-panel mb-3 p-3">
          <PipelineConfigForm
            kbId={kb?.id}
            value={config}
            onChange={setConfig}
            compact
            lockedEmbedding={{
              model: kb?.embedding_model || config.embedding_model,
              note: "Fixed by the knowledge base. Change it on the knowledge base page.",
            }}
            rerankLabel="Reranking"
            rerankHint="Which reranker ran is shown on each answer, exactly as the backend returns it."
            rerankNote="With a reranker on, at most 30 results are returned, however high Top K is."
          />
          <p className="mt-2 text-[10.5px] text-muted-foreground">
            These settings are sent with your next question and saved on this conversation.
          </p>
        </div>
      ) : null}

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_360px]">
        <section className="kf-panel flex flex-col overflow-hidden">
          <div className="max-h-[58vh] min-h-[320px] flex-1 overflow-y-auto p-3">
            <MessageThread messages={messages} pending={pending} onSelect={(message) => setSelectedId(message.id)} selectedId={latest?.id} />
          </div>

          <div className="border-t border-border p-2.5">
            {sendError ? (
              <div className="mb-2 rounded-md border border-destructive/40 p-2 text-[11.5px] text-destructive">
                <p>{sendError}</p>
                <p className="mt-1 text-muted-foreground">
                  Your question was saved in this conversation and is back in the box. Sending it again asks it a second time.
                </p>
              </div>
            ) : null}
            <div className="flex items-end gap-2">
              <textarea
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    send();
                  }
                }}
                rows={2}
                data-testid="assistant-input"
                placeholder="Ask about your notes — e.g. what does the retry node check before giving up?"
                className="kf-input min-h-[44px] flex-1 resize-none py-2"
              />
              <Button size="sm" className="h-10 px-3" data-testid="assistant-send" onClick={send} disabled={running || !input.trim()} aria-label="Send question">
                {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              </Button>
            </div>
            <p className="mt-1.5 text-[10px] text-muted-foreground">
              Enter to send · Shift+Enter for a new line · retrieval is limited to this knowledge base
            </p>
          </div>
        </section>

        <div className="lg:sticky lg:top-4 lg:self-start">
          <InspectorPanel message={latest} />
        </div>
      </div>
    </div>
  );
}
