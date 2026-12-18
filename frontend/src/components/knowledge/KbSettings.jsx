import { useState } from "react";
import { Loader2 } from "lucide-react";
import { CHUNKING_OPTIONS, EMBEDDING_OPTIONS, labelFor } from "@/lib/ragConfig";
import EmbeddingOptions from "@/components/EmbeddingOptions";
import { useStartEmbedding, useUpdateKnowledgeBase } from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { KB_LIMITS, validateKbValues } from "@/lib/kbLimits";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/kf/Primitives";

export default function KbSettings({ kb }) {
  const [values, setValues] = useState({
    name: kb.name || "",
    description: kb.description || "",
    chunking_strategy: kb.chunking_strategy || "recursive",
    chunk_size: kb.chunk_size ?? 800,
    chunk_overlap: kb.chunk_overlap ?? 0,
    embedding_model: kb.embedding_model || "semantic-minilm",
  });
  const [message, setMessage] = useState({ kind: "", text: "" });
  const update = useUpdateKnowledgeBase(kb.id);
  const embed = useStartEmbedding(kb.id);
  const busy = update.isPending || embed.isPending;
  const embedding = Boolean(kb.embedding_target);

  const patch = (changes) => {
    setValues((previous) => ({ ...previous, ...changes }));
    setMessage({ kind: "", text: "" });
  };

  const save = async () => {
    const problem = validateKbValues(values);
    if (problem) {
      setMessage({ kind: "error", text: problem });
      return;
    }
    const fields = {
      name: values.name.trim(),
      description: values.description.trim(),
      chunking_strategy: values.chunking_strategy,
      chunk_size: Number(values.chunk_size),
      chunk_overlap: Number(values.chunk_overlap),
    };
    // Only what changed is sent. The embedding model is NOT part of the PATCH: it has its own endpoint, which re-embeds.
    const changed = Object.fromEntries(Object.entries(fields).filter(([key, value]) => value !== (kb[key] ?? "")));
    const modelChanged = values.embedding_model !== kb.embedding_model;
    if (!Object.keys(changed).length && !modelChanged) {
      setMessage({ kind: "ok", text: "Nothing to save." });
      return;
    }
    try {
      if (Object.keys(changed).length) await update.mutateAsync(changed);
      if (modelChanged) await embed.mutateAsync(values.embedding_model);
      setMessage({
        kind: "ok",
        text: modelChanged
          ? `Saved. Re-embedding the existing chunks with ${labelFor(EMBEDDING_OPTIONS, values.embedding_model)} in the background.`
          : "Saved. Reprocess a document to apply new chunking settings.",
      });
    } catch (error) {
      setMessage({ kind: "error", text: errorMessage(error) });
    }
  };

  return (
    <div className="kf-panel max-w-2xl p-4">
      <h3 className="font-heading text-[13.5px] font-semibold text-foreground">Indexing settings</h3>
      <p className="mt-0.5 text-[11px] text-muted-foreground">
        Chunking changes apply to documents you reprocess; already indexed chunks keep their original settings. Changing
        the embedding model re-embeds the existing chunks in the background and does not re-split them.
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field label="Name">
          <input className="kf-input" value={values.name} maxLength={KB_LIMITS.nameMax} onChange={(event) => patch({ name: event.target.value })} />
        </Field>
        <Field label="Description">
          <input
            className="kf-input"
            value={values.description}
            maxLength={KB_LIMITS.descriptionMax}
            onChange={(event) => patch({ description: event.target.value })}
          />
        </Field>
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
        <Field label="Embedding model" hint={`Active: ${kb.embedding_model}`}>
          <select
            className="kf-select"
            value={values.embedding_model}
            disabled={embedding}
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

      {embedding ? (
        <p className="mt-3 flex items-center gap-1.5 text-[11.5px] text-amber-700">
          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Re-embedding with {kb.embedding_target}. This page refreshes by itself.
        </p>
      ) : null}
      {!embedding && kb.embedding_error ? (
        <p className="mt-3 text-[11.5px] text-destructive">The last re-embedding job failed: {kb.embedding_error}</p>
      ) : null}

      <div className="mt-3 flex items-center gap-3">
        <Button size="sm" onClick={save} disabled={busy || embedding}>
          {busy ? "Saving…" : "Save settings"}
        </Button>
        {message.text ? (
          <span className={message.kind === "error" ? "text-[11.5px] text-destructive" : "text-[11.5px] text-emerald-600"}>{message.text}</span>
        ) : null}
      </div>
    </div>
  );
}
