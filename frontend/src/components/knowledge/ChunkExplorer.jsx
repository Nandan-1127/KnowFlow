import { useState } from "react";
import { ChevronLeft, ChevronRight, Loader2, Layers } from "lucide-react";
import { useChunks } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/kf/Primitives";

const PAGE_SIZE = 30; // backend maximum is 200

export default function ChunkExplorer({ kbId, documents }) {
  const [documentId, setDocumentId] = useState("");
  const [offset, setOffset] = useState(0);
  const query = useChunks(kbId, { document_id: documentId || undefined, limit: PAGE_SIZE, offset });
  const state = query.data ?? { items: [], total: 0 };
  const loading = query.isPending;
  const from = state.total ? offset + 1 : 0;
  const to = offset + state.items.length;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <select className="kf-select max-w-xs" value={documentId} onChange={(event) => {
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
        <span className="font-mono text-[10.5px] text-muted-foreground">
          {state.total} chunk{state.total === 1 ? "" : "s"} · showing {from}–{to}
        </span>
        <div className="ml-auto flex items-center gap-1">
          <Button size="sm" variant="outline" disabled={offset === 0 || query.isFetching} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} title="Previous page">
            <ChevronLeft className="h-3.5 w-3.5" />
          </Button>
          <Button size="sm" variant="outline" disabled={to >= state.total || query.isFetching} onClick={() => setOffset(offset + PAGE_SIZE)} title="Next page">
            <ChevronRight className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {query.isError ? (
        <p className="rounded-xl border border-destructive/30 bg-destructive/5 p-3 text-[12px] text-destructive">
          Could not load chunks: {errorMessage(query.error)}
        </p>
      ) : loading ? (
        <div className="flex items-center gap-2 rounded-xl border border-border p-4 text-[12px] text-muted-foreground">
          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading chunks…
        </div>
      ) : !state.items.length ? (
        <div className="rounded-xl border border-dashed border-border px-4 py-8 text-center">
          <Layers className="mx-auto h-5 w-5 text-muted-foreground" strokeWidth={1.6} />
          <p className="mt-2 text-[12.5px] font-medium text-foreground">No chunks indexed</p>
          <p className="mt-1 text-[11.5px] text-muted-foreground">Upload a document to generate chunks and embeddings.</p>
        </div>
      ) : (
        <div className="space-y-2">
          {state.items.map((chunk) => (
            <article key={chunk.id} className="kf-panel p-3">
              <div className="flex flex-wrap items-center gap-1.5">
                <Chip tone="primary">#{chunk.chunk_index}</Chip>
                <Chip>{chunk.document_name}</Chip>
                {chunk.page ? <Chip>page {chunk.page}</Chip> : null}
                {chunk.section ? <Chip>{chunk.section.slice(0, 28)}</Chip> : null}
                <span className="ml-auto font-mono text-[10px] text-muted-foreground">
                  {chunk.char_count} chars · ~{chunk.token_count} tok · {chunk.embedding_model || "no embedding model"}
                </span>
              </div>
              <p className="mt-2 whitespace-pre-wrap text-[12px] leading-relaxed text-foreground/90">
                {chunk.text.length > 480 ? `${chunk.text.slice(0, 480)}…` : chunk.text}
              </p>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}