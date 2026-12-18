import { useRef, useState } from "react";
import { FileUp, Loader2, ClipboardPaste } from "lucide-react";
import { usePasteDocument, useUploadDocument } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { KB_LIMITS } from "@/lib/kbLimits";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export default function DocumentUploader({ kbId }) {
  const inputRef = useRef(null);
  const upload = useUploadDocument(kbId);
  const paste = usePasteDocument(kbId);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [pasting, setPasting] = useState(false);
  const [pasteTitle, setPasteTitle] = useState("");
  const [pasteText, setPasteText] = useState("");
  const [dragging, setDragging] = useState(false);

  // The backend answers "queued" at once; extraction, chunking and embedding run in the background and the document
  // list below polls the real status (and the real failure message).
  const ingestFiles = async (fileList) => {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    setBusy(true);
    setError("");
    const problems = [];
    for (const file of files) {
      setStatus(`Uploading ${file.name}…`);
      try {
        await upload.mutateAsync(file);
      } catch (uploadError) {
        problems.push(`${file.name}: ${errorMessage(uploadError)}`);
      }
    }
    if (problems.length) setError(problems.join(" "));
    setBusy(false);
    setStatus("");
  };

  const ingestPaste = async () => {
    if (!pasteText.trim()) return;
    if (pasteText.length > KB_LIMITS.pasteMax) {
      setError(`Pasted text is limited to ${KB_LIMITS.pasteMax.toLocaleString("en-US")} characters.`);
      return;
    }
    setBusy(true);
    setError("");
    setStatus("Sending pasted text…");
    try {
      await paste.mutateAsync({ name: pasteTitle.trim().slice(0, KB_LIMITS.documentNameMax) || "Pasted notes", text: pasteText });
      setPasteText("");
      setPasteTitle("");
      setPasting(false);
    } catch (pasteError) {
      setError(errorMessage(pasteError));
    } finally {
      setBusy(false);
      setStatus("");
    }
  };

  return (
    <div className="kf-panel p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-heading text-[13.5px] font-semibold text-foreground">Add documents</h3>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            PDF, DOCX, TXT or MD · uploaded files are stored privately · processing runs in the background
          </p>
        </div>
        <button
          type="button"
          onClick={() => setPasting((value) => !value)}
          className="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-primary hover:underline"
        >
          <ClipboardPaste className="h-3.5 w-3.5" /> {pasting ? "Hide text input" : "Paste text instead"}
        </button>
      </div>

      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          ingestFiles(event.dataTransfer.files);
        }}
        className={cn(
          "mt-3 flex flex-col items-center justify-center rounded-lg border border-dashed px-4 py-6 text-center transition",
          dragging ? "border-primary bg-primary/5" : "border-border bg-muted/20"
        )}
      >
        {busy ? (
          <>
            <Loader2 className="h-5 w-5 animate-spin text-primary" />
            <p className="mt-2 text-[12px] text-muted-foreground">{status || "Processing…"}</p>
          </>
        ) : (
          <>
            <FileUp className="h-5 w-5 text-muted-foreground" strokeWidth={1.6} />
            <p className="mt-2 text-[12.5px] text-foreground">Drop files here, or</p>
            <Button type="button" size="sm" variant="outline" className="mt-2" onClick={() => inputRef.current?.click()}>
              Choose files
            </Button>
            <p className="mt-2 text-[10.5px] text-muted-foreground">
              Scanned PDFs without a text layer cannot be indexed.
            </p>
          </>
        )}
        <input
          ref={inputRef}
          type="file"
          data-testid="doc-file-input"
          multiple
          accept=".pdf,.docx,.txt,.md"
          className="hidden"
          onChange={(event) => {
            ingestFiles(event.target.files);
            event.target.value = "";
          }}
        />
      </div>

      {pasting ? (
        <div className="mt-3 space-y-2">
          <input
            className="kf-input"
            placeholder="Title — e.g. Lecture 4: Retrieval augmented generation"
            value={pasteTitle}
            onChange={(event) => setPasteTitle(event.target.value)}
          />
          <textarea
            className="kf-input min-h-[110px] py-2"
            placeholder="Paste your notes, transcript or problem set here…"
            value={pasteText}
            onChange={(event) => setPasteText(event.target.value)}
          />
          <div className="flex justify-end">
            <Button type="button" size="sm" disabled={busy || !pasteText.trim()} onClick={ingestPaste}>
              Index text
            </Button>
          </div>
        </div>
      ) : null}

      {error ? <p className="mt-2 text-[11.5px] text-destructive">{error}</p> : null}
    </div>
  );
}