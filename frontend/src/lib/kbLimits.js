// Limits copied from the backend (schemas/knowledge.py, schemas/document.py). The server stays the authority; this only
// gives a message before the request. Embedding ids are the three the backend accepts.
export const KB_LIMITS = {
  nameMax: 120,
  descriptionMax: 400,
  chunkSizeMin: 200,
  chunkSizeMax: 4000,
  overlapMin: 0,
  overlapMax: 1000,
  pasteMax: 400_000,
  documentNameMax: 200,
  uploadMaxMb: 10,
};
export const CHUNKING_IDS = ["fixed", "recursive", "structure"];
export const EMBEDDING_IDS = ["hashed-128", "semantic-minilm", "semantic-bge"];

/** Returns an error message, or "" when the values would be accepted. `partial` skips name checks (settings form). */
export function validateKbValues(values, { requireName = true } = {}) {
  const name = String(values.name ?? "").trim();
  if (requireName && !name) return "Name is required.";
  if (name.length > KB_LIMITS.nameMax) return `Name must be at most ${KB_LIMITS.nameMax} characters.`;
  if (String(values.description ?? "").trim().length > KB_LIMITS.descriptionMax) {
    return `Description must be at most ${KB_LIMITS.descriptionMax} characters.`;
  }
  if (!CHUNKING_IDS.includes(values.chunking_strategy)) return "Pick a chunking strategy.";
  if (!EMBEDDING_IDS.includes(values.embedding_model)) return "Pick one of the three embedding models.";
  const size = Number(values.chunk_size);
  const overlap = Number(values.chunk_overlap);
  if (!Number.isInteger(size) || size < KB_LIMITS.chunkSizeMin || size > KB_LIMITS.chunkSizeMax) {
    return `Chunk size must be a whole number from ${KB_LIMITS.chunkSizeMin} to ${KB_LIMITS.chunkSizeMax}.`;
  }
  if (!Number.isInteger(overlap) || overlap < KB_LIMITS.overlapMin || overlap > KB_LIMITS.overlapMax) {
    return `Overlap must be a whole number from ${KB_LIMITS.overlapMin} to ${KB_LIMITS.overlapMax}.`;
  }
  if (overlap >= size) return "Overlap must be smaller than the chunk size.";
  return "";
}
