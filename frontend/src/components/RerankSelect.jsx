import { Field } from "@/components/kf/Primitives";
import { useCapabilities } from "@/lib/api/hooks";
import { CROSS_ENCODER_NOTE, CROSS_ENCODER_UNAVAILABLE, RERANK_OPTIONS, normaliseRerank } from "@/lib/ragConfig";

/**
 * The one reranker control (Assistant, Studio variants, Evaluation run form): Off | Heuristic (lexical) | Cross-encoder (neural).
 * `value` may still be a boolean from an older saved config; it is shown as the mode it maps to.
 * GET /capabilities is asked once per page load. If it says the cross-encoder cannot run, that option is disabled
 * with the reason. If the call failed or is still loading, nothing is claimed and the option stays selectable
 * (the backend refuses a cross-encoder run without the ml package, with the install hint).
 */
export default function RerankSelect({ value, onChange, label = "Reranking", hint = null, note = null, compact = false }) {
  const capabilities = useCapabilities();
  const mode = normaliseRerank(value);
  const crossAvailable = capabilities.data ? capabilities.data.rerankers_available.includes("cross-encoder") : null;
  const blurb = RERANK_OPTIONS.find((option) => option.id === mode)?.blurb;

  return (
    <div className="space-y-1">
      <Field label={label} hint={compact ? null : hint || blurb}>
        <select className="kf-select" value={mode} onChange={(event) => onChange(event.target.value)} aria-label={label}>
          {RERANK_OPTIONS.map((option) => {
            const blocked = option.id === "cross-encoder" && crossAvailable === false;
            return (
              <option key={option.id} value={option.id} disabled={blocked} title={blocked ? CROSS_ENCODER_UNAVAILABLE : undefined}>
                {option.label}
                {blocked ? ` — ${CROSS_ENCODER_UNAVAILABLE}` : ""}
              </option>
            );
          })}
        </select>
      </Field>
      {mode === "cross-encoder" && crossAvailable === false ? (
        <p className="text-[10.5px] leading-relaxed text-destructive">
          Cross-encoder is selected but this server cannot run it: {CROSS_ENCODER_UNAVAILABLE}. A run would fail.
        </p>
      ) : null}
      {mode === "cross-encoder" && crossAvailable !== false ? (
        <p className="text-[10.5px] leading-relaxed text-muted-foreground">{CROSS_ENCODER_NOTE}</p>
      ) : null}
      {note && mode !== "none" ? <p className="text-[10.5px] leading-relaxed text-muted-foreground">{note}</p> : null}
    </div>
  );
}
