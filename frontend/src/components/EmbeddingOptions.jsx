import { useCapabilities } from "@/lib/api/hooks";
import { CROSS_ENCODER_UNAVAILABLE, EMBEDDING_OPTIONS } from "@/lib/ragConfig";

/**
 * The <option>s of every embedding select. A semantic model is disabled only when GET /capabilities says it cannot
 * run; while that call is loading or has failed nothing is claimed and every option stays selectable.
 */
export default function EmbeddingOptions() {
  const capabilities = useCapabilities();
  return EMBEDDING_OPTIONS.map((option) => {
    const blocked =
      option.family === "semantic" && capabilities.data ? !capabilities.data.semantic_models_available.includes(option.id) : false;
    return (
      <option key={option.id} value={option.id} disabled={blocked}>
        {option.label}
        {blocked ? ` — ${CROSS_ENCODER_UNAVAILABLE}` : ""}
      </option>
    );
  });
}
