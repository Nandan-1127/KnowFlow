import { useState } from "react";
import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useChunks } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";

const PAGE_SIZE = 30;
export const MAX_LABELS = 50; // backend limit per question

/**
 * Minimal chunk-level label picker: pages through the knowledge base's chunk list and ticks chunks.
 * A label is {chunk_id, document_id, chunk_index}; the server adds the text hash when it saves, which is what lets it
 * re-find a chunk after re-chunking. Labels only stay valid on this knowledge base (not on shadow copies).
 */
export default function ChunkPicker({ kbId, documents, selected, onChange }) {
  const [documentId, setDocumentId] = useState("");
  const [offset, setOffset] = useState(0);
  const query = useChunks(kbId, { document_id: documentId || undefined, limit: PAGE_SIZE, offset });
  const page = query.data ?? { items: [], total: 0 };
  const chosen = new Set(selected.map((label) => label.chunk_id));
  const full = selected.length >= MAX_LABELS;

  const toggle = (chunk) => {
    if (chosen.has(chunk.id)) onChange(selected.filter((label) => label.chunk_id !== chunk.id));
    else if (!full) onChange([...selected, { chunk_id: chunk.id, document_id: chunk.document_id, chunk_index: chunk.chunk_index }]);
  };

  return (
    <div className="mt-2 space-y-2 rounded-lg border border-border bg-muted/20 p-2">
      <div className="flex flex-wrap items-center gap-2">
        <select
          className="kf-select max-w-[220px]"
          value={documentId}
          onChange={(event) => {
            setDocumentId(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">All documents</option>
          {documents.map((document) => (
            <option key={document.id} value={document.id}>
              {document.name}
            </option>
          ))}
        </select>
        <span className="font-mono text-[10px] text-muted-foreground">
          {selected.length}/{MAX_LABELS} chosen · {page.total} chunks
        </span>
        <div className="ml-auto flex gap-1">
          <Button size="sm" variant="outline" disabled={offset === 0 || query.isFetching} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} aria-label="Previous page">
            <ChevronLeft className="h-3.5 w-3.5" />
          </Button>
          <Button size="sm" variant="outline" disabled={offset + page.items.length >= page.total || query.isFetching} onClick={() => setOffset(offset + PAGE_SIZE)} aria-label="Next page">
            <ChevronRight className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
      {query.isError ? (
        <p className="text-[11px] text-destructive">Could not load chunks: {errorMessage(query.error)}</p>
      ) : query.isPending ? (
        <p className="flex items-center gap-2 text-[11px] text-muted-foreground">
          <Loader2 className="h-3 w-3 animate-spin" /> Loading chunks…
        </p>
      ) : !page.items.length ? (
        <p className="text-[11px] text-muted-foreground">No chunks to pick from.</p>
      ) : (
        <ul className="max-h-56 space-y-1 overflow-y-auto">
          {page.items.map((chunk) => (
            <li key={chunk.id}>
              <label className="flex cursor-pointer items-start gap-2 rounded-md border border-border bg-card p-1.5 text-[11px] hover:border-primary/30">
                <input type="checkbox" className="mt-0.5" checked={chosen.has(chunk.id)} disabled={!chosen.has(chunk.id) && full} onChange={() => toggle(chunk)} />
                <span className="min-w-0">
                  <span className="font-mono text-[9.5px] text-muted-foreground">
                    {chunk.document_name} · chunk #{chunk.chunk_index}
                    {chunk.page != null ? ` · p.${chunk.page}` : ""}
                  </span>
                  <span className="block text-foreground/80">{chunk.text.length > 160 ? `${chunk.text.slice(0, 160)}…` : chunk.text}</span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
