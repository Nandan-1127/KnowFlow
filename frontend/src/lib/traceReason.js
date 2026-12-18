/**
 * The reason a trace is not "ok", exactly as the backend stored it.
 * A warning trace (the LLM fell back to the extractive answer) keeps its reason in `error` ("LLM fallback used: ...")
 * and in `models.llm_fallback_reason`; an error trace keeps its message in `error`.
 */
export function traceReason(trace) {
  if (!trace || trace.status === "ok") return "";
  return trace.error || trace.models?.llm_fallback_reason || "";
}
