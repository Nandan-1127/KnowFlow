import { Chip } from "@/components/kf/Primitives";
import { useTrace } from "@/lib/api/hooks";
import { normaliseRerank } from "@/lib/ragConfig";

// The backend records generation and model labels on the TRACE (`models.llm_used`, `models.llm_fallback_reason`,
// `models.llm`, `models.rerank`, `models.embedding`), not on the message. Labels are shown exactly as stored.
const REASON_TEXT = {
  not_configured: "no language model is configured",
  auth_failed: "the provider rejected the API key",
  rate_limited: "the provider is rate limited",
  timeout: "the provider timed out",
  bad_output: "the provider returned an unusable answer",
  provider_error: "the provider request failed",
};

// Only used when the trace stored no reranker label: the label is the setting, not proof of what ran.
const configuredRerank = (value) => {
  const mode = normaliseRerank(value);
  return mode === "none" ? "none" : `${mode} (from settings; label not recorded)`;
};

export function describeTrace(trace, config) {
  const models = trace?.models || {};
  const known = typeof models.llm_used === "boolean";
  const reason = models.llm_fallback_reason && models.llm_fallback_reason !== "none" ? models.llm_fallback_reason : "";
  return {
    known,
    usedLlm: known && models.llm_used,
    reason,
    reasonText: reason ? REASON_TEXT[reason] || reason : "",
    llmModel: models.llm || "",
    rerank: models.rerank || (config ? configuredRerank(config.rerank) : ""),
    embedding: models.embedding || config?.embedding_model || "",
  };
}

/** Chips for one assistant message: generation (extractive fallback or LLM), reranker label, embedding model. */
export default function AnswerBadges({ traceId, config, detailed = false }) {
  const { data, isPending, isError } = useTrace(traceId);
  const info = describeTrace(data?.trace, config);

  if (traceId && isPending) {
    return <span className="font-mono text-[9.5px] text-muted-foreground">loading labels…</span>;
  }

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-1.5">
        {info.known && !info.usedLlm ? (
          <Chip tone="warning">extractive answer (no LLM)</Chip>
        ) : info.known ? (
          <Chip tone="success">LLM{info.llmModel ? ` · ${info.llmModel}` : ""}</Chip>
        ) : (
          <Chip>{isError ? "generation label unavailable" : "generation not recorded"}</Chip>
        )}
        {info.rerank ? <Chip>rerank: {info.rerank}</Chip> : null}
        {info.embedding ? <Chip>embedding: {info.embedding}</Chip> : null}
      </div>
      {info.known && !info.usedLlm ? (
        <p className="text-[10.5px] leading-relaxed text-muted-foreground">
          {detailed ? "This answer is the strongest retrieved passages, not generated text. " : ""}
          Reason: {info.reasonText || "not recorded"}
          {info.reason ? <span className="font-mono"> ({info.reason})</span> : null}.
        </p>
      ) : null}
    </div>
  );
}
