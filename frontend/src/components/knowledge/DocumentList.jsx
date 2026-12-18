import { useState } from "react";
import { Loader2, RotateCcw, Trash2, FileText } from "lucide-react";
import { useDeleteDocument, useReprocessDocument } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { Chip, StatusPill } from "@/components/kf/Primitives";
import { Button } from "@/components/ui/button";

function formatSize(bytes) {
  if (!bytes) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// "ready" wording follows the pipeline (services/ingestion/pipeline.py): chunked AND embedded with the KB's model.
// The embedding model is only claimed when the document row actually carries one.
function statusTitle(document) {
  if (document.status === "ready") {
    return document.embedding_model
      ? `Ready: chunked and embedded with ${document.embedding_model}`
      : "Ready: chunked. No embedding model is recorded for this document.";
  }
  if (document.status === "queued") return "Queued: waiting for the background worker";
  if (document.status === "processing") return "Processing: extracting, chunking and embedding";
  if (document.status === "failed") return "Failed: see the message below";
  return document.status;
}

export default function DocumentList({ documents, kb, loading = false }) {
  const [errors, setErrors] = useState({});
  const reprocessMutation = useReprocessDocument();
  const deleteMutation = useDeleteDocument();
  const pendingId = reprocessMutation.isPending ? reprocessMutation.variables : deleteMutation.isPending ? deleteMutation.variables : "";

  const run = async (document, action, mutation) => {
    setErrors((previous) => ({ ...previous, [document.id]: "" }));
    try {
      await mutation.mutateAsync(document.id);
    } catch (error) {
      setErrors((previous) => ({ ...previous, [document.id]: `${action} failed: ${errorMessage(error)}` }));
    }
  };
  const reprocess = (document) => run(document, "Reprocess", reprocessMutation);
  const remove = (document) => run(document, "Delete", deleteMutation);

  if (loading) {
    return <div className="h-20 animate-pulse rounded-xl border border-border bg-muted/40" />;
  }

  if (!documents.length) {
    return (
      <div className="rounded-xl border border-dashed border-border px-4 py-8 text-center">
        <FileText className="mx-auto h-5 w-5 text-muted-foreground" strokeWidth={1.6} />
        <p className="mt-2 text-[12.5px] font-medium text-foreground">No documents yet</p>
        <p className="mt-1 text-[11.5px] text-muted-foreground">Add a PDF, DOCX, TXT or paste text above to index it.</p>
      </div>
    );
  }

  return (
    <div className="kf-panel divide-y divide-border">
      {documents.map((document) => (
        <div key={document.id} data-testid="doc-row" className="flex flex-wrap items-center gap-3 p-3">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="truncate text-[12.5px] font-medium text-foreground">{document.name}</span>
              <Chip>{document.file_type}</Chip>
              <span title={statusTitle(document)} data-testid="doc-status">
                <StatusPill status={document.status} />
              </span>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[10px] text-muted-foreground">
              <span>{document.chunk_count || 0} chunks</span>
              <span>·</span>
              {document.page_count ? (
                <>
                  <span>{document.page_count} pages</span>
                  <span>·</span>
                </>
              ) : null}
              <span>{formatSize(document.size_bytes)}</span>
              {document.processing_ms ? (
                <>
                  <span>·</span>
                  <span>indexed in {document.processing_ms} ms</span>
                </>
              ) : null}
            </div>
            {document.status === "ready" && document.embedding_model ? (
              <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                chunked and embedded · {document.embedding_model} · {document.chunking_strategy}
              </p>
            ) : null}
            {document.status === "queued" || document.status === "processing" ? (
              <p className="mt-1 flex items-center gap-1 text-[10.5px] text-amber-700">
                <Loader2 className="h-3 w-3 animate-spin" /> {document.status}… this list refreshes by itself
              </p>
            ) : null}
            {/* The backend's own text: the failure reason, or (on a ready document) a warning such as the 300-chunk cut. */}
            {document.error ? (
              <p className={`mt-1 text-[10.5px] ${document.status === "failed" ? "text-destructive" : "text-amber-700"}`}>
                {document.error}
              </p>
            ) : null}
            {errors[document.id] ? <p className="mt-1 text-[10.5px] text-destructive">{errors[document.id]}</p> : null}
          </div>
          <div className="flex items-center gap-1.5">
            <Button
              size="sm"
              variant="outline"
              disabled={pendingId === document.id || document.status === "queued" || document.status === "processing"}
              onClick={() => reprocess(document)}
              title="Re-chunk with the current knowledge base settings"
            >
              {pendingId === document.id ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RotateCcw className="h-3.5 w-3.5" />
              )}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={pendingId === document.id}
              onClick={() => remove(document)}
              title="Delete document and its chunks"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      ))}
    </div>
  );
}