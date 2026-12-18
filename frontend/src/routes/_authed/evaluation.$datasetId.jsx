import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Loader2, Pencil, Play, Save, Trash2 } from "lucide-react";
import DatasetQuestions from "@/components/evaluation/DatasetQuestions";
import RunDetail from "@/components/evaluation/RunDetail";
import { describeLabelErrors } from "@/components/evaluation/labelErrors";
import PipelineConfigForm from "@/components/PipelineConfigForm";
import { Button } from "@/components/ui/button";
import { Chip, StatusPill, Toggle } from "@/components/kf/Primitives";
import { isNotFound, toRagConfigBody, toRunBody } from "@/lib/api/adapters";
import {
  useCreateRun,
  useDataset,
  useDeleteDataset,
  useDeleteRun,
  useDocuments,
  useUpdateDataset,
} from "@/lib/api/hooks";
import { errorMessage } from "@/lib/api/hooks/errors";
import { DEFAULT_CONFIG, configLabel, mergeConfig } from "@/lib/ragConfig";
import { formatDate, pct } from "@/lib/format";

export const Route = createFileRoute("/_authed/evaluation/$datasetId")({ component: DatasetPage });

function DatasetPage() {
  const { datasetId } = Route.useParams();
  const navigate = useNavigate();
  const { data, isPending, isError, error, refetch } = useDataset(datasetId);
  const kbId = data?.dataset?.knowledge_base_id || "";
  const documentsQuery = useDocuments(kbId);
  const updateMutation = useUpdateDataset(datasetId);
  const runMutation = useCreateRun(datasetId);
  const deleteRunMutation = useDeleteRun();
  const deleteDatasetMutation = useDeleteDataset();

  const [questions, setQuestions] = useState([]);
  const [config, setConfig] = useState(DEFAULT_CONFIG);
  const [llmEval, setLlmEval] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [problems, setProblems] = useState([]);
  const [runError, setRunError] = useState("");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({ name: "", description: "" });
  const startedFor = useRef("");

  // Load the saved questions once per dataset; a refetch must not overwrite edits that are not saved yet.
  useEffect(() => {
    if (!data?.dataset || startedFor.current === datasetId) return;
    startedFor.current = datasetId;
    setQuestions(data.dataset.questions || []);
    setDraft({ name: data.dataset.name, description: data.dataset.description || "" });
    if (data.kb?.embedding_model) setConfig((current) => ({ ...current, embedding_model: data.kb.embedding_model }));
  }, [data, datasetId]);

  if (isPending) return <div className="h-48 animate-pulse rounded-xl border border-border bg-muted/40" />;
  if (isError || !data?.dataset) {
    return (
      <div className="space-y-2">
        <p className="text-[13px] text-muted-foreground">
          {!isError || isNotFound(error) ? "This dataset no longer exists." : `Could not load this dataset: ${errorMessage(error)}`}
        </p>
        {isError && !isNotFound(error) ? (
          <Button size="sm" variant="outline" onClick={() => refetch()}>
            Try again
          </Button>
        ) : null}
        <div>
          <Link to="/evaluation" className="text-[11.5px] text-primary hover:underline">
            Evaluation Lab
          </Link>
        </div>
      </div>
    );
  }

  const { dataset, kb } = data;
  const runs = data.runs || [];
  const documents = documentsQuery.data || [];
  const selectedRun = runs.find((row) => row.id === selectedRunId) || runs[0] || null;
  const running = runMutation.isPending;
  const saving = updateMutation.isPending;
  const labelled = questions.filter((row) => (row.relevant_documents || []).length || (row.relevant_chunks || []).length).length;
  const dirty = JSON.stringify(questions) !== JSON.stringify(dataset.questions || []);

  const save = async () => {
    setProblems([]);
    try {
      const saved = await updateMutation.mutateAsync({ questions });
      setQuestions(saved.questions || questions); // the server fills ids and chunk text hashes
      return true;
    } catch (failure) {
      setProblems(describeLabelErrors(failure));
      return false;
    }
  };

  const saveDetails = async () => {
    try {
      await updateMutation.mutateAsync({ name: draft.name.trim() || dataset.name, description: draft.description });
      setEditing(false);
    } catch (failure) {
      setProblems([errorMessage(failure, "Could not save the details.")]);
    }
  };

  const run = async () => {
    setRunError("");
    if (dirty && !(await save())) return;
    try {
      const created = await runMutation.mutateAsync(
        toRunBody({ config: toRagConfigBody(config, kb?.embedding_model), llmEval })
      );
      setSelectedRunId(created.id);
    } catch (failure) {
      setRunError(errorMessage(failure, "The run failed."));
    }
  };

  const removeRun = (event, runRow) => {
    event.stopPropagation();
    if (!window.confirm(`Delete the run "${runRow.name || formatDate(runRow.created_date)}"?`)) return;
    deleteRunMutation.mutate(runRow.id);
  };

  const removeDataset = async () => {
    if (!window.confirm(`Delete "${dataset.name}", its questions and all ${runs.length} runs?`)) return;
    try {
      await deleteDatasetMutation.mutateAsync(datasetId);
      navigate({ to: "/evaluation" });
    } catch {
      /* the global toast shows the message */
    }
  };

  return (
    <div>
      <Link to="/evaluation" className="mb-4 inline-flex items-center gap-1 text-[11.5px] text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-3 w-3" /> Evaluation Lab
      </Link>

      <div className="mb-4 border-b border-border pb-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <div className="kf-label mb-1.5">Dataset · {kb?.name || "knowledge base"}</div>
            {editing ? (
              <div className="max-w-xl space-y-1.5">
                <input className="kf-input" value={draft.name} maxLength={120} onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
                <input
                  className="kf-input"
                  value={draft.description}
                  maxLength={400}
                  onChange={(event) => setDraft({ ...draft, description: event.target.value })}
                  placeholder="Description (optional)"
                />
                <div className="flex gap-2">
                  <Button size="sm" onClick={saveDetails} disabled={saving || !draft.name.trim()}>
                    Save details
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                    Cancel
                  </Button>
                </div>
              </div>
            ) : (
              <>
                <h1 className="font-heading text-[1.4rem] font-semibold tracking-tight text-foreground">{dataset.name}</h1>
                {dataset.description ? <p className="mt-1 text-[12px] text-muted-foreground">{dataset.description}</p> : null}
              </>
            )}
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <Chip>{questions.length} questions</Chip>
              <Chip tone={labelled ? "success" : "warning"}>{labelled} labelled</Chip>
              <Chip>{runs.length} runs</Chip>
              {kb ? <Chip>embedding: {kb.embedding_model}</Chip> : null}
            </div>
          </div>
          <div className="flex gap-1">
            <Button size="sm" variant="ghost" onClick={() => setEditing((value) => !value)} aria-label="Edit name and description">
              <Pencil className="h-3.5 w-3.5" />
            </Button>
            <Button size="sm" variant="ghost" onClick={removeDataset} disabled={deleteDatasetMutation.isPending} aria-label="Delete dataset">
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </div>

      <div className="grid gap-3 lg:grid-cols-[1fr_1fr]">
        <section className="kf-panel p-4">
          <DatasetQuestions
            questions={questions}
            onChange={setQuestions}
            documents={documents}
            documentsReady={!documentsQuery.isPending}
            kbId={kbId}
          />
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" onClick={save} disabled={saving || !dirty}>
              <Save className="mr-1.5 h-3.5 w-3.5" /> {saving ? "Saving…" : "Save questions"}
            </Button>
            <span className="text-[10.5px] text-muted-foreground">
              {dirty ? "Unsaved changes. Running saves them first." : "All changes saved."}
            </span>
          </div>
          {problems.length ? (
            <ul className="mt-2 space-y-0.5 rounded-md border border-destructive/40 p-2 text-[11px] text-destructive">
              {problems.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          ) : null}
        </section>

        <section className="kf-panel p-4">
          <h3 className="font-heading text-[13px] font-semibold text-foreground">Run configuration</h3>
          <p className="mt-0.5 text-[10.5px] text-muted-foreground">One variable at a time, same dataset. Evaluation allows Top K 1 to 20.</p>
          <div className="mt-3">
            <PipelineConfigForm
              kbId={kbId}
              value={config}
              onChange={setConfig}
              compact
              lockedEmbedding={{
                model: kb?.embedding_model || config.embedding_model,
                note: "Evaluation uses the knowledge base's own embedding model.",
              }}
              rerankNote="With a reranker on, at most 30 results are returned."
            />
          </div>
          <div className="mt-2">
            <Toggle
              checked={llmEval}
              onChange={setLlmEval}
              label="LLM answer judge (optional)"
              hint="Asks a language model to answer and grade up to 20 scored questions that have an expected answer. A 1–5 opinion, not a measurement. Uses provider credits; skipped if no model is configured."
            />
          </div>
          <Button size="sm" className="mt-3 w-full" onClick={run} disabled={running || saving || !labelled}>
            {running ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Play className="mr-1.5 h-3.5 w-3.5" />}
            {running ? "Evaluating… this can take a while" : labelled ? `Run on ${labelled} labelled questions` : "Label a question first"}
          </Button>
          {runError ? <p className="mt-2 text-[11.5px] text-destructive">{runError}</p> : null}
        </section>
      </div>

      <section className="mt-3">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="font-heading text-[13.5px] font-semibold text-foreground">Runs</h2>
          <span className="font-mono text-[10px] text-muted-foreground">{runs.length} saved</span>
        </div>
        {!runs.length ? (
          <p className="rounded-xl border border-dashed border-border p-4 text-[11.5px] text-muted-foreground">
            No runs yet. Label at least one question, then run the evaluation.
          </p>
        ) : (
          <div className="kf-panel divide-y divide-border">
            {runs.map((runRow) => (
              <div
                key={runRow.id}
                role="button"
                tabIndex={0}
                onClick={() => setSelectedRunId(runRow.id)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") setSelectedRunId(runRow.id);
                }}
                className={`flex w-full cursor-pointer items-center gap-3 p-3 text-left transition ${
                  selectedRun?.id === runRow.id ? "bg-primary/[0.04]" : "hover:bg-muted/40"
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[12.5px] font-medium text-foreground">{runRow.name || `Run ${formatDate(runRow.created_date)}`}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-muted-foreground">
                    <span>{formatDate(runRow.created_date)}</span>
                    <span>·</span>
                    <span>{configLabel(runRow.config)}</span>
                    <span>·</span>
                    <span>k={runRow.metrics?.k ?? runRow.config?.top_k}</span>
                    <span>·</span>
                    <span>{runRow.metrics?.label_level || "no"} labels</span>
                  </div>
                </div>
                <StatusPill status={runRow.status} />
                <span className="w-16 shrink-0 text-right font-mono text-[11px] text-foreground" title="NDCG@K">
                  {runRow.metrics?.ndcg_at_k == null ? "—" : pct(runRow.metrics.ndcg_at_k, 1)}
                </span>
                <button
                  type="button"
                  onClick={(event) => removeRun(event, runRow)}
                  disabled={deleteRunMutation.isPending}
                  aria-label="Delete run"
                  className="text-muted-foreground transition hover:text-destructive"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </section>

      {selectedRun ? (
        <section className="kf-panel mt-3 p-4">
          <div className="mb-3">
            <h2 className="font-heading text-[13.5px] font-semibold text-foreground">Metrics · {selectedRun.name || formatDate(selectedRun.created_date)}</h2>
            <p className="mt-0.5 font-mono text-[10px] text-muted-foreground">
              {selectedRun.chunk_source} · {selectedRun.chunk_count ?? 0} chunk pool · {selectedRun.total_ms ?? 0} ms · {configLabel(selectedRun.config)}
            </p>
          </div>
          <RunDetail run={selectedRun} runs={runs} />
        </section>
      ) : null}
    </div>
  );
}
