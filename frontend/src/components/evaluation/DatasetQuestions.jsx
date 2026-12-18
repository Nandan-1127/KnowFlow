import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/kf/Primitives";
import ChunkPicker from "@/components/evaluation/ChunkPicker";

// Labels are document ids and chunk labels, not names: the backend rejects anything else (422).
// A question with chunk labels is scored at chunk level, otherwise at document level, otherwise it is not scored.
export default function DatasetQuestions({ questions, onChange, documents, kbId, documentsReady = true }) {
  const [pickerFor, setPickerFor] = useState(-1);
  const update = (index, patch) =>
    onChange(questions.map((question, i) => (i === index ? { ...question, ...patch } : question)));

  const add = () =>
    onChange([
      ...questions,
      { id: `q-${Date.now()}-${questions.length}`, question: "", expected_answer: "", relevant_documents: [], relevant_chunks: [] },
    ]);

  const documentName = (id) => documents.find((document) => document.id === id)?.name;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="font-heading text-[13px] font-semibold text-foreground">Questions & relevance labels</h3>
          <p className="mt-0.5 text-[10.5px] leading-relaxed text-muted-foreground">
            Label which documents, or which exact chunks, answer each question. Chunk labels are stricter: if a question has
            any, it is scored at chunk level. Without a label the question is not scored.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={add}>
          <Plus className="mr-1.5 h-3.5 w-3.5" /> Add
        </Button>
      </div>

      {!questions.length ? (
        <p className="rounded-lg border border-dashed border-border p-3 text-[11.5px] text-muted-foreground">
          No questions yet. Add three to start — one lookup, one comparison and one multi-step question.
        </p>
      ) : null}

      {questions.map((question, index) => {
        const docs = question.relevant_documents || [];
        const chunks = question.relevant_chunks || [];
        return (
          <div key={question.id || index} className="rounded-lg border border-border p-2.5">
            <div className="flex items-start gap-2">
              <span className="mt-2 font-mono text-[10px] text-muted-foreground">{index + 1}</span>
              <div className="min-w-0 flex-1 space-y-1.5">
                <input
                  className="kf-input h-9 text-[12px]"
                  value={question.question || ""}
                  onChange={(event) => update(index, { question: event.target.value })}
                  placeholder="e.g. Why does BM25 miss paraphrased questions?"
                />

                <div className="flex flex-wrap items-center gap-1.5">
                  {docs.map((id) => (
                    <button
                      key={id}
                      type="button"
                      title="Remove this document label"
                      onClick={() => update(index, { relevant_documents: docs.filter((value) => value !== id) })}
                    >
                      <Chip tone={documentName(id) || !documentsReady ? "primary" : "danger"}>
                        {documentName(id) || (documentsReady ? "document not in this KB" : "document")} ×
                      </Chip>
                    </button>
                  ))}
                  <select
                    className="kf-select h-8 max-w-[220px] text-[11px]"
                    value=""
                    onChange={(event) => event.target.value && update(index, { relevant_documents: [...docs, event.target.value] })}
                  >
                    <option value="">{docs.length ? "Add another relevant document…" : "Add a relevant document…"}</option>
                    {documents
                      .filter((document) => !docs.includes(document.id))
                      .map((document) => (
                        <option key={document.id} value={document.id}>
                          {document.name}
                        </option>
                      ))}
                  </select>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  {chunks.length ? <Chip tone="success">{chunks.length} chunk label{chunks.length === 1 ? "" : "s"} · chunk level</Chip> : null}
                  <Button size="sm" variant="outline" onClick={() => setPickerFor(pickerFor === index ? -1 : index)}>
                    {pickerFor === index ? "Close chunk picker" : chunks.length ? "Edit chunk labels" : "Label exact chunks"}
                  </Button>
                  {chunks.length ? (
                    <button type="button" className="text-[10.5px] text-muted-foreground underline" onClick={() => update(index, { relevant_chunks: [] })}>
                      clear chunk labels
                    </button>
                  ) : null}
                </div>
                {pickerFor === index ? (
                  <ChunkPicker kbId={kbId} documents={documents} selected={chunks} onChange={(next) => update(index, { relevant_chunks: next })} />
                ) : null}

                <input
                  className="kf-input h-9 text-[12px]"
                  value={question.expected_answer || ""}
                  onChange={(event) => update(index, { expected_answer: event.target.value })}
                  placeholder="Expected answer (optional — only questions with one can be judged by the LLM)"
                />
              </div>
              <button
                type="button"
                onClick={() => {
                  setPickerFor(-1);
                  onChange(questions.filter((_, i) => i !== index));
                }}
                className="mt-2 text-muted-foreground transition hover:text-destructive"
                aria-label="Remove question"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}
