import { useEffect, useState } from "react";
import { Chip } from "@/components/kf/Primitives";
import AnswerBadges from "@/components/assistant/AnswerBadges";
import { cn } from "@/lib/utils";

/** The answer is generated before the request returns (no streaming), so the only honest progress is elapsed time. */
function Elapsed() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, []);
  return <span className="font-mono text-[10px] text-muted-foreground">{seconds}s</span>;
}

export default function MessageThread({ messages, pending, onSelect, selectedId }) {
  if (!messages.length && !pending) {
    return (
      <div className="flex h-full min-h-[280px] flex-col items-center justify-center px-6 text-center">
        <div className="rounded-full border border-border bg-muted/40 p-3">
          <svg viewBox="0 0 24 24" className="h-5 w-5 text-muted-foreground" fill="none" stroke="currentColor" strokeWidth="1.6">
            <path d="M21 12a8 8 0 1 1-3.1-6.3" strokeLinecap="round" />
            <path d="M8 10h8M8 14h5" strokeLinecap="round" />
          </svg>
        </div>
        <p className="mt-3 font-heading text-[14px] font-semibold text-foreground">Ask your notes a question</p>
        <p className="mt-1 max-w-sm text-[11.5px] leading-relaxed text-muted-foreground">
          Try “How does bounded retry work in this pipeline?” or “Compare dense and hybrid retrieval for lecture notes.”
          Every answer shows the passages it used.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {messages.map((message) => {
        const isUser = message.role === "user";
        if (isUser) {
          return (
            <div key={message.id} className="flex justify-end">
              <div className="max-w-[85%] rounded-xl rounded-br-sm bg-foreground px-3 py-2 text-[12.5px] leading-relaxed text-background">
                {message.content}
              </div>
            </div>
          );
        }
        const active = selectedId === message.id;
        return (
          <button
            key={message.id}
            type="button"
            data-testid="assistant-answer"
            onClick={() => onSelect?.(message)}
            className={cn(
              "w-full rounded-xl border px-3 py-2.5 text-left transition",
              active ? "border-primary/40 bg-primary/[0.03]" : "border-border bg-card hover:border-primary/25"
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="kf-label text-[9px]">Answer</span>
              <span className="font-mono text-[9.5px] text-muted-foreground">{message.latency_ms ?? 0} ms</span>
            </div>
            <p data-testid="assistant-answer-text" className="mt-1.5 whitespace-pre-wrap text-[12.5px] leading-relaxed text-foreground">
              {message.content}
            </p>
            <div className="mt-2">
              <AnswerBadges traceId={message.trace_id} config={message.analysis?.config} />
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {(message.citations || []).map((citation) => {
                const evidence = (message.evidence || [])[citation - 1];
                return (
                  <span key={citation} data-testid="assistant-citation">
                    <Chip tone="primary">
                      [{citation}] {evidence ? evidence.document_name?.slice(0, 24) : "source"}
                    </Chip>
                  </span>
                );
              })}
              {message.analysis?.classification?.intent ? <Chip>{message.analysis.classification.intent}</Chip> : null}
              {message.analysis?.retries ? <Chip tone="warning">{message.analysis.retries} retries</Chip> : null}
              <span className="ml-auto text-[10px] font-medium text-primary">Inspect →</span>
            </div>
          </button>
        );
      })}

      {pending ? (
        <>
          <div className="flex justify-end">
            <div className="max-w-[85%] rounded-xl rounded-br-sm bg-foreground px-3 py-2 text-[12.5px] leading-relaxed text-background">
              {pending}
            </div>
          </div>
          <div className="rounded-xl border border-dashed border-border px-3 py-3">
            <div className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-primary" />
              <span className="text-[11.5px] text-muted-foreground">
                Working on the answer. This can take several seconds; the server replies once, so no step-by-step progress is shown.
              </span>
              <Elapsed />
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}