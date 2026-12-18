import { useState } from "react";
import { CHUNKING_OPTIONS, DEFAULT_KB_CONFIG } from "@/lib/ragConfig";
import { useCapabilities } from "@/lib/api/hooks";
import EmbeddingOptions from "@/components/EmbeddingOptions";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/kf/Primitives";
import { KB_LIMITS, validateKbValues } from "@/lib/kbLimits";
import { cn } from "@/lib/utils";

const PRESETS = [
  {
    id: "notes",
    label: "Study notes",
    blurb: "Structure-aware, 900 chars — keeps each heading and its notes together.",
    values: { chunking_strategy: "structure", chunk_size: 900, chunk_overlap: 150, embedding_model: "semantic-minilm" },
  },
  {
    id: "slides",
    label: "Lecture slides",
    blurb: "Fixed-size, 600 chars — slides have little prose, so short windows win.",
    values: { chunking_strategy: "fixed", chunk_size: 600, chunk_overlap: 100, embedding_model: "semantic-minilm" },
  },
  {
    id: "papers",
    label: "Papers & readings",
    blurb: "Recursive, 1000 chars with 200 overlap — dense paragraphs need context.",
    values: { chunking_strategy: "recursive", chunk_size: 1000, chunk_overlap: 200, embedding_model: "semantic-bge" },
  },
];

export default function KnowledgeBaseDialog({ open, onOpenChange, onSubmit }) {
  const [values, setValues] = useState({
    name: "",
    description: "",
    ...DEFAULT_KB_CONFIG,
  });
  const [preset, setPreset] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const capabilities = useCapabilities();

  const patch = (changes) => {
    setValues((previous) => ({ ...previous, ...changes }));
    setError("");
  };

  const submit = async (event) => {
    event.preventDefault();
    const problem = validateKbValues(values);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError("");
    try {
      await onSubmit({
        ...values,
        name: values.name.trim(),
        description: values.description.trim(),
        chunk_size: Number(values.chunk_size),
        chunk_overlap: Number(values.chunk_overlap),
      });
      setValues((previous) => ({ ...previous, name: "", description: "" }));
    } catch (submitError) {
      setError(String(submitError?.message || submitError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="font-heading">New knowledge base</DialogTitle>
          <DialogDescription>
            Pick a starting preset, then upload PDF, DOCX, TXT or MD files. The pipeline extracts text, chunks it and
            generates embeddings.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={submit} className="space-y-4">
          <div className="grid gap-2 sm:grid-cols-3">
            {PRESETS.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setPreset(item.id);
                  // a preset picks its semantic model only when the server says it can run it
                  const { embedding_model, ...rest } = item.values;
                  const usable = capabilities.data?.semantic_models_available.includes(embedding_model);
                  patch(usable ? item.values : { ...rest, embedding_model: DEFAULT_KB_CONFIG.embedding_model });
                }}
                className={cn(
                  "rounded-lg border p-2.5 text-left transition",
                  preset === item.id
                    ? "border-primary/50 bg-primary/5 ring-1 ring-primary/20"
                    : "border-border hover:bg-muted/50"
                )}
              >
                <div className="text-[12.5px] font-medium text-foreground">{item.label}</div>
                <p className="mt-1 text-[10.5px] leading-snug text-muted-foreground">{item.blurb}</p>
              </button>
            ))}
          </div>

          <Field label="Name">
            <input
              className="kf-input"
              value={values.name}
              maxLength={KB_LIMITS.nameMax}
              onChange={(event) => patch({ name: event.target.value })}
              data-testid="kb-name"
              placeholder="AI & ML course notes"
              autoFocus
            />
          </Field>

          <Field label="Description" hint="Optional — what this corpus covers.">
            <input
              className="kf-input"
              value={values.description}
              maxLength={KB_LIMITS.descriptionMax}
              onChange={(event) => patch({ description: event.target.value })}
              placeholder="Lectures, problem sets and revision sheets"
            />
          </Field>

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Chunking strategy">
              <select
                className="kf-select"
                value={values.chunking_strategy}
                onChange={(event) => patch({ chunking_strategy: event.target.value })}
              >
                {CHUNKING_OPTIONS.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Embedding model">
              <select
                className="kf-select"
                data-testid="kb-embedding"
                value={values.embedding_model}
                onChange={(event) => patch({ embedding_model: event.target.value })}
              >
                <EmbeddingOptions />
              </select>
            </Field>
            <Field label="Chunk size (characters)">
              <input
                type="number"
                min={KB_LIMITS.chunkSizeMin}
                max={KB_LIMITS.chunkSizeMax}
                step={50}
                className="kf-input"
                value={values.chunk_size}
                onChange={(event) => patch({ chunk_size: event.target.value === "" ? "" : Number(event.target.value) })}
              />
            </Field>
            <Field label="Overlap (characters)">
              <input
                type="number"
                min={KB_LIMITS.overlapMin}
                max={KB_LIMITS.overlapMax}
                step={10}
                className="kf-input"
                value={values.chunk_overlap}
                onChange={(event) => patch({ chunk_overlap: event.target.value === "" ? "" : Number(event.target.value) })}
              />
            </Field>
          </div>

          {error ? <p className="text-[12px] text-destructive">{error}</p> : null}

          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" data-testid="kb-create-submit" disabled={busy || !values.name.trim()}>
              {busy ? "Creating…" : "Create knowledge base"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}