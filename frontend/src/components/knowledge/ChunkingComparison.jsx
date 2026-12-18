import { useState } from "react";
import { Loader2, GitCompareArrows } from "lucide-react";
import { useChunkPreview } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { CHUNKING_OPTIONS } from "@/lib/ragConfig";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/kf/Primitives";

export default function ChunkingComparison({ documents, kb }) {
  const [chosenId, setChosenId] = useState("");
  const documentId = documents.some((document) => document.id === chosenId) ? chosenId : documents[0]?.id || "";
  const preview = useChunkPreview();
  const result = preview.data ? { variants: preview.data } : null;
  const loading = preview.isPending;
  const error = preview.isError ? errorMessage(preview.error) : "";

  // Nothing is saved: the backend previews one config per request, so this sends one request per strategy.
  const run = () => {
    if (!documentId) return;
    preview.mutate({
      documentId,
      configs: CHUNKING_OPTIONS.map((option) => ({
        chunking_strategy: option.id,
        chunk_size: kb.chunk_size,
        chunk_overlap: kb.chunk_overlap,
      })),
    });
  };

  return (
    <div className="kf-panel p-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h3 className="font-heading text-[13.5px] font-semibold text-foreground">Compare chunking strategies</h3>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            Same document, same size and overlap — only the splitter changes. Nothing is saved; token counts are estimates.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select className="kf-select h-9 max-w-[240px]" value={documentId} onChange={(event) => setChosenId(event.target.value)}>
            {documents.length ? (
              documents.map((document) => (
                <option key={document.id} value={document.id}>
                  {document.name}
                </option>
              ))
            ) : (
              <option value="">No documents</option>
            )}
          </select>
          <Button size="sm" variant="outline" onClick={run} disabled={loading || !documentId}>
            {loading ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <GitCompareArrows className="mr-1.5 h-3.5 w-3.5" />}
            Compare
          </Button>
        </div>
      </div>

      {error ? <p className="mt-2 text-[11.5px] text-destructive">{error}</p> : null}

      {result ? (
        <div className="mt-3 grid gap-3 lg:grid-cols-3">
          {result.variants.map((variant) => {
            const option = CHUNKING_OPTIONS.find((item) => item.id === variant.chunking_strategy);
            return (
              <div key={variant.chunking_strategy} className="rounded-lg border border-border p-3">
                <div className="flex items-center justify-between">
                  <span className="text-[12.5px] font-medium text-foreground">{option?.label}</span>
                  <Chip tone="primary">{variant.stats.count} chunks</Chip>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1.5 font-mono text-[10px] text-muted-foreground">
                  <span>avg {variant.stats.avg_chars} chars</span>
                  <span>·</span>
                  <span>~{variant.stats.avg_tokens} tok (estimate)</span>
                  {variant.stats.sections ? (
                    <>
                      <span>·</span>
                      <span>{variant.stats.sections} sections</span>
                    </>
                  ) : null}
                </div>
                {variant.dropped_by_cap > 0 || variant.warning ? (
                  <p className="mt-2 text-[10.5px] text-amber-700">
                    {variant.warning || `${variant.dropped_by_cap} chunks dropped by the per-document limit.`} This preview is
                    capped ({variant.total_before_cap} chunks before the cap).
                  </p>
                ) : null}
                <div className="mt-2 space-y-1.5">
                  {variant.chunks.slice(0, 3).map((sample, index) => (
                    <p
                      key={index}
                      className="line-clamp-3 rounded border border-border/70 bg-muted/30 p-1.5 text-[10.5px] leading-relaxed text-muted-foreground"
                    >
                      {sample.text}
                    </p>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <p className="mt-3 text-[11.5px] text-muted-foreground">
          Run the comparison to see how each splitter divides the same text.
        </p>
      )}
    </div>
  );
}