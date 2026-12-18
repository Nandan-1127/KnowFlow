import { createFileRoute } from "@tanstack/react-router";
import PageHeader from "@/components/PageHeader";
import { Chip } from "@/components/kf/Primitives";

export const Route = createFileRoute("/_authed/documentation")({ component: DocumentationPage });

const SECTIONS = [
  { id: "honesty", label: "Real vs heuristic" },
  { id: "architecture", label: "Architecture" },
  { id: "ingestion", label: "Ingestion & chunking" },
  { id: "embeddings", label: "Embedding engines" },
  { id: "retrieval", label: "Retrieval strategies" },
  { id: "intelligence", label: "Query orchestration" },
  { id: "reranking", label: "Reranking" },
  { id: "generation", label: "Answer generation" },
  { id: "evaluation", label: "Evaluation metrics" },
  { id: "playbook", label: "Experiment playbook" },
  { id: "observability", label: "Observability" },
  { id: "configuration", label: "Configuration reference" },
];

function H2({ id, children }) {
  return (
    <h2 id={id} className="scroll-mt-6 font-heading text-[1.05rem] font-semibold tracking-tight text-foreground">
      {children}
    </h2>
  );
}

function P({ children }) {
  return <p className="mt-2 text-[12.5px] leading-[1.75] text-muted-foreground">{children}</p>;
}

function Code({ children }) {
  return (
    <code className="rounded bg-muted px-1 py-0.5 font-mono text-[11px] text-foreground">{children}</code>
  );
}

function Row({ title, body }) {
  return (
    <div className="rounded-lg border border-border p-2.5">
      <div className="text-[11.5px] font-medium text-foreground">{title}</div>
      <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">{body}</p>
    </div>
  );
}

function DocumentationPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Reference"
        title="Documentation"
        description="How this lab works end to end, and which parts are real models, which are heuristics, and which are not available yet."
      />

      <div className="lg:grid lg:grid-cols-[190px_1fr] lg:gap-8">
        <nav className="mb-4 hidden lg:block">
          <div className="sticky top-4 space-y-0.5">
            <div className="kf-label mb-1.5">On this page</div>
            {SECTIONS.map((section) => (
              <a
                key={section.id}
                href={`#${section.id}`}
                className="block rounded px-2 py-1 text-[11.5px] text-muted-foreground transition hover:bg-muted hover:text-foreground"
              >
                {section.label}
              </a>
            ))}
          </div>
        </nav>

        <div className="max-w-3xl space-y-7">
          <section>
            <H2 id="honesty">Real vs heuristic</H2>
            <P>
              The labels in this app are the names the backend records. This table says what each one actually is, so
              nothing here should be read as more than it is.
            </P>
            <div className="mt-3 overflow-hidden rounded-lg border border-border">
              <table className="w-full border-collapse text-left">
                <thead className="bg-muted/50">
                  <tr>
                    <th className="kf-label px-3 py-2 text-[9px]">Part</th>
                    <th className="kf-label px-3 py-2 text-[9px]">What it is</th>
                    <th className="kf-label px-3 py-2 text-[9px]">Kind</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    ["hashed-128", "Feature-hashing vectors, 128 dimensions, no model. The default for new knowledge bases, because it works without the ml package.", "heuristic"],
                    ["semantic-minilm · semantic-bge", "all-MiniLM-L6-v2 and bge-small-en-v1.5 (384 dimensions), run locally. They need the optional ml package and a one-time model download.", "neural model"],
                    ["BM25", "Classic keyword scoring.", "algorithm"],
                    ["heuristic-rerank", "A lexical score (term overlap, character trigrams, term proximity, best-sentence locality, length fit). Not a neural model. One of the three Reranking choices (Off, Heuristic, Cross-encoder); it is the default.", "heuristic"],
                    ["cross-encoder", "ms-marco-MiniLM-L-6-v2, a neural model that reads query and passage together. Selectable as Reranking: Cross-encoder (neural) in the Assistant, Studio and Evaluation. It needs the optional ml package and a one-time download (about 90 MB), and runs slower than the heuristic. If the package is missing the option is disabled; it never falls back to the heuristic.", "neural model, selectable"],
                    ["LangGraph workflow", "A real LangGraph StateGraph. Its routing rules (classify, decompose, rewrite, evidence check) are fixed patterns, not a language model.", "real library, rule-based steps"],
                    ["Answer", "Written by the configured LLM when one is set up and answers. Otherwise an extractive fallback that quotes passages. The trace says which one ran.", "LLM or extractive"],
                    ["Evidence check", "Share of query terms covered by the top passages. It does not judge whether an answer is true.", "heuristic"],
                    ["LLM judge (Evaluation)", "Optional. A model's opinion for up to 20 questions that have an expected answer. It is not ground truth.", "LLM opinion"],
                  ].map(([part, what, kind]) => (
                    <tr key={part} className="border-t border-border align-top">
                      <td className="px-3 py-1.5 font-mono text-[10.5px] text-foreground">{part}</td>
                      <td className="px-3 py-1.5 text-[11px] text-muted-foreground">{what}</td>
                      <td className="px-3 py-1.5 text-[11px] text-foreground">{kind}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section>
            <H2 id="architecture">Architecture</H2>
            <P>
              KnowFlow AI is split into independent components with one orchestrator on top. The retrieval algorithms,
              embedding models, reranker and metric functions know nothing about each other. The query workflow decides
              which of them runs, in what order, and whether to try again.
            </P>
            <div className="mt-3 space-y-1.5 rounded-xl border border-border bg-card p-3">
              {[
                ["Documents", "PDF (text layer only) · DOCX · TXT · MD · pasted notes"],
                ["Extraction & chunking", "fixed · recursive · structure-aware"],
                ["Embeddings", "hashed-128 (heuristic) · MiniLM and BGE (neural, optional)"],
                ["Retrieval", "dense · BM25 · hybrid · RRF"],
                ["Orchestration", "LangGraph StateGraph · rule-based classify, decompose, assess, retry"],
                ["Reranker", "off · heuristic-rerank (lexical) · cross-encoder (neural, optional)"],
                ["Answer stage", "LLM with citations, or extractive fallback"],
                ["Evaluation & observability", "Precision@K · Recall@K · MAP · MRR · NDCG · traces"],
              ].map(([title, detail], index) => (
                <div key={title} className="flex items-center gap-2.5">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded bg-foreground font-mono text-[9px] text-background">
                    {index + 1}
                  </span>
                  <span className="w-[150px] shrink-0 text-[11.5px] font-medium text-foreground">{title}</span>
                  <span className="text-[11px] text-muted-foreground">{detail}</span>
                </div>
              ))}
            </div>
          </section>

          <section>
            <H2 id="ingestion">Document ingestion & chunking</H2>
            <P>
              A new document is <Code>queued</Code>, then <Code>processing</Code>, then <Code>ready</Code> or{" "}
              <Code>failed</Code>. Processing extracts text, splits it into chunks and embeds each chunk with the
              knowledge base's embedding model. <strong className="font-medium text-foreground">Ready means chunked and
              embedded</strong> with that model. If the model cannot load (for example the optional ml package is not
              installed) the document is marked failed and the error says why. A ready document can still carry a
              warning in its error field, for example when the 300-chunk limit per document cut it short.
            </P>
            <P>
              Supported files are TXT, MD, DOCX and PDF. A PDF needs a text layer: there is no OCR, so a scanned PDF
              fails with a message saying so. PDF pages and DOCX headings are kept as metadata on each chunk. TXT and MD
              have no real pages.
            </P>
            <div className="mt-3 grid gap-2 sm:grid-cols-3">
              <Row title="Fixed-size" body="Cuts every N characters with a fixed overlap. Predictable and fast, but can slice a sentence in half." />
              <Row title="Recursive" body="Splits on paragraph breaks, then sentences, then characters. The default." />
              <Row title="Structure-aware" body="Splits at headings it detects and prefixes each chunk with its heading. It depends on how recognisable the headings are." />
            </div>
            <P>
              Chunk size (200 to 4000) and overlap are measured in characters. Reprocessing a document re-runs the
              pipeline with the knowledge base's current settings.
            </P>
          </section>

          <section>
            <H2 id="embeddings">Embedding models</H2>
            <P>Embeddings are computed inside the backend. No external embedding API is called. Three ids exist:</P>
            <ul className="mt-2 space-y-1.5 text-[12.5px] leading-relaxed text-muted-foreground">
              <li>
                <span className="font-medium text-foreground">hashed-128</span>: a heuristic, not a neural model.
                Signed token hashing in 128 dimensions. It matches on shared words, so “cost” and “price” land far
                apart. It is deterministic and needs no extra install, so it is the default for new knowledge bases.
              </li>
              <li>
                <span className="font-medium text-foreground">semantic-minilm</span>: the neural model
                all-MiniLM-L6-v2, 384 dimensions. Needs the optional ml package.
              </li>
              <li>
                <span className="font-medium text-foreground">semantic-bge</span>: the neural model
                bge-small-en-v1.5, 384 dimensions. Needs the optional ml package.
              </li>
            </ul>
            <P>
              The two neural models run on CPU through the optional <Code>ml</Code> package (sentence-transformers
              plus a CPU build of torch). Their weights are downloaded once from Hugging Face on first use and cached.
              Changing a knowledge base's embedding model starts a background job that adds vectors for the new
              model; while it runs the knowledge base shows the target model. Searching with a model that has no
              vectors yet finds nothing.
            </P>
          </section>

          <section>
            <H2 id="retrieval">Retrieval strategies</H2>
            <div className="mt-2 space-y-2">
              <Row title="Dense" body="Cosine similarity between the query vector and each chunk vector, scaled to 0..1. Strong on paraphrase with a neural model; with hashed-128 it is closer to word matching." />
              <Row title="BM25" body="Term-frequency scoring with inverse document frequency and length normalisation (k₁ = 1.5, b = 0.75). Strong on exact terms, weak on paraphrase." />
              <Row title="Hybrid" body="Min-max normalises both score lists and blends them (dense weight 0.55, BM25 weight 0.45). The default." />
              <Row title="RRF" body="Reciprocal rank fusion: sums 1/(60 + rank) across the dense and BM25 rankings. Robust when the two score scales are not comparable." />
            </div>
            <P>
              The Filters control in the Assistant, Studio and Evaluation settings limits retrieval by document, section
              text and page range; filters are applied before scoring. Every returned passage keeps its document, page and section, so a citation can be traced
              back to its source.
            </P>
          </section>

          <section>
            <H2 id="intelligence">Query orchestration (LangGraph)</H2>
            <P>
              KnowFlow answers a question by running it through a <strong className="font-medium text-foreground">LangGraph
              StateGraph</strong>: a small graph of steps that share one state object and record a trace (name,
              status, milliseconds) for every step they run.
            </P>
            <h3 className="mt-3 text-[12px] font-medium text-foreground">The steps</h3>
            <ol className="mt-2 space-y-1 text-[12px] leading-relaxed text-muted-foreground">
              <li><Code>rewrite_query</Code>: turns a follow-up (“why does it fail?”) into a standalone query using the conversation history.</li>
              <li><Code>classify_query</Code>: labels intent and complexity with fixed patterns, then routes.</li>
              <li><Code>decompose_query</Code>: splits comparative and multi-hop questions into subqueries.</li>
              <li><Code>retrieve</Code>: runs the configured retrieval method.</li>
              <li><Code>rerank</Code>: optional pass over the candidates with the chosen reranker, heuristic-rerank or cross-encoder (skipped when Reranking is Off).</li>
              <li><Code>assess</Code>: measures how many query terms the top passages cover and decides whether the evidence is sufficient.</li>
              <li><Code>rewrite_retry</Code>: if it is not, broadens the query, switches to hybrid retrieval and goes back to retrieve. The retry count is capped by max_retries (at most 4).</li>
              <li><Code>generate</Code>: writes the answer (see Answer generation).</li>
              <li><Code>finalize</Code>: records the outcome: answered, low_confidence, no_evidence or conversational.</li>
            </ol>
            <h3 className="mt-3 text-[12px] font-medium text-foreground">What is rule-based and what is not</h3>
            <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[12.5px] leading-relaxed text-muted-foreground">
              <li>
                <span className="font-medium text-foreground">Classification, decomposition and follow-up rewriting are
                rule-based.</span> They use fixed patterns (regular expressions and word lists), not a language model.
                They are fast and repeatable, and they can be wrong on unusual phrasing.
              </li>
              <li>
                <span className="font-medium text-foreground">The evidence check is heuristic too:</span> it measures how
                many query terms the top passages cover. It is not a judgement of whether the answer is true.
              </li>
              <li>
                <span className="font-medium text-foreground">Retrieval and reranking are separate components</span>, not
                part of the graph's own logic. Retrieval can be keyword (BM25), dense (embeddings), hybrid or RRF. In this
                app the reranker is off, the lexical heuristic-rerank, or the neural cross-encoder.
              </li>
              <li>
                <span className="font-medium text-foreground">Generation</span> is the only step that calls a language
                model, and only when an LLM provider is configured.
              </li>
            </ul>
            <h3 className="mt-3 text-[12px] font-medium text-foreground">LLM variants of the routing steps</h3>
            <P>
              LLM-based classification, decomposition and rewriting are <strong className="font-medium text-foreground">not
              implemented</strong>. There is no setting that turns them on.
            </P>
            <h3 className="mt-3 text-[12px] font-medium text-foreground">Memory between requests</h3>
            <P>
              Each question gets a fresh in-memory graph state. Nothing is kept between requests except what is stored
              in the database: the conversation messages, which supply the history used to rewrite follow-ups, and the
              trace. There is no Postgres checkpointer.
            </P>
            <h3 className="mt-3 text-[12px] font-medium text-foreground">How it was checked</h3>
            <P>
              20 scripted queries produce the same step sequence, retries and outcome in the graph, in a plain state
              machine, and in the original JavaScript implementation (golden file). The scripted retrieval is invented
              test data, so this proves the routing, not answer quality.
            </P>
          </section>

          <section>
            <H2 id="reranking">Reranking</H2>
            <P>
              Retrieval scores query and passage separately. A reranker reads them together and reorders the top
              candidates (at most the first 30; with a reranker on, at most 30 results come back even if top k is
              larger). Two rerankers exist and you choose one (or Off); the label on every result is the exact name:
            </P>
            <div className="mt-2 space-y-2">
              <Row title="heuristic-rerank (default)" body="A weighted lexical score over term overlap, character-trigram match, proximity of matched terms, best-sentence locality and a length fit. It is not a neural model and runs in milliseconds. Choose Heuristic (lexical) in the Reranking select of the Assistant, Studio or Evaluation." />
              <Row title="cross-encoder (selectable, needs the ml package)" body="ms-marco-MiniLM-L-6-v2, a neural model, through the optional ml package. Choose Cross-encoder (neural) in the Reranking select. The model (about 90 MB) downloads on first use and runs get slower. If the server does not have the ml package the option is disabled with the reason. It never falls back to the heuristic: a missing package or a failed load is an error that says why." />
            </div>
            <P>
              Reranking helps when the right passage is retrieved but ranked too low. It cannot promote a passage that
              was never retrieved. The inspector shows the rank before and after for every passage.
            </P>

            <P>
              What is measured: for every result the app shows the exact reranker label, the rank before and after, the rerank score
              and the rerank time in milliseconds. What is not measured: this app ships no benchmark of the cross-encoder, so it
              does not claim it is more accurate than the heuristic. The model was trained on a general web-search passage set,
              not on your documents. To find out whether it helps on your data, compare Off, Heuristic and Cross-encoder in Studio
              and run Evaluation on your own labelled questions. Rerank scores from different rerankers are on different scales.
            </P>
          </section>

          <section>
            <H2 id="generation">Answer generation</H2>
            <P>
              Only the top passages reach the answer stage, numbered and labelled with their source. When an LLM
              provider is configured (LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in the backend settings; any service that
              accepts the chat-completions format), the model is asked to answer from those passages alone and cite them
              with <Code>[n]</Code>. Invalid citation numbers are dropped. A valid number shows the model pointed at a
              retrieved passage; it does not prove the passage supports the claim.
            </P>
            <P>
              <strong className="font-medium text-foreground">Extractive fallback.</strong> If no provider is set up, the
              call fails, or the reply cannot be used, the answer is built without a model: the first two sentences of
              the top three passages, cited, with a fixed low confidence. It is labelled “extractive answer (no LLM)”
              and its trace has status warning with the reason. With no evidence at all, a fixed “could not retrieve any
              evidence” text is returned. The fallback text says “could not be reached” only when the
              provider gave no response at all; the trace carries the reason code.
            </P>
          </section>

          <section>
            <H2 id="evaluation">Evaluation methodology</H2>
            <P>
              A dataset is a list of questions, each labelled with the documents (or specific chunks) that answer it,
              and optionally an expected answer. A run sends every question through retrieval and scores the ranked
              result. A document label counts a retrieved chunk as relevant when it belongs to a labelled document. A
              chunk label counts it only when it is that chunk. A chunk label that can no longer be matched to a current
              chunk is reported as stale, not scored as a miss. Runs are synchronous and can be slow.
            </P>
            <div className="mt-3 space-y-2 rounded-lg border border-border bg-card p-3 font-mono text-[11px] text-foreground">
              <div>Precision@K = relevant retrieved in top K / K</div>
              <div>Recall@K = relevant retrieved in top K / labelled items (capped at 1)</div>
              <div>AP = (Σ precision at each relevant rank) / labelled items (capped at 1)</div>
              <div>MAP = mean of AP across questions</div>
              <div>MRR = 1 / rank of the first relevant passage</div>
              <div>NDCG@K = DCG@K / IDCG@K, gain 1 per relevant passage, log₂ discount</div>
            </div>
            <P>
              With document-level labels, each labelled document counts once: only its best-ranked chunk is a relevant
              hit, and later chunks of the same document are not. With chunk-level labels every labelled chunk counts.
              All metrics stay within 0 to 1. Runs saved before this change keep their old numbers. Evaluation measures
              retrieval, not the answer text.
            </P>
            <P>
              Read the metrics together. High recall with low precision means the right passage is in the list but
              buried. High precision with low recall means the pool is too small or the filters too tight. MRR moves
              first when reranking works, because it only looks at the top of the list.
            </P>
          </section>

          <section>
            <H2 id="playbook">Experiment playbook</H2>
            <P>
              The method is: hold everything constant except one setting, measure the same way twice, and only then
              trust the difference. The numbers below are rules of thumb, not tested thresholds.
            </P>
            <ol className="mt-2 space-y-2 text-[12px] leading-relaxed text-muted-foreground">
              <li>
                <span className="font-medium text-foreground">1. Build a small labelled set.</span> A handful of
                questions from your own notes is a start. More questions reduce noise.
              </li>
              <li>
                <span className="font-medium text-foreground">2. Get a baseline.</span> Run the dataset with the
                configuration you already have and write the numbers down.
              </li>
              <li>
                <span className="font-medium text-foreground">3. Change one thing.</span> Reranking off versus a reranker is the
                cheapest first experiment; the embedding model is another.
              </li>
              <li>
                <span className="font-medium text-foreground">4. Re-run the same dataset</span> and compare. With only
                a few questions, small differences are usually noise.
              </li>
              <li>
                <span className="font-medium text-foreground">5. Treat chunking last.</span> Chunking changes what can
                be retrieved at all.
              </li>
            </ol>
            <P>
              <strong className="font-medium text-foreground">Pipeline Studio</strong> runs one query through 2 to 4
              variants side by side. A variant that changes chunking or the embedding model is built as a hidden copy of
              the knowledge base, which can take time (status “preparing”) and is bounded by the 300-chunk limit per
              document. Studio ranks variants by the mean score of their top 3 results. That is a similarity score, not
              relevance, and score scales differ between methods, so use Evaluation to judge which variant is
              actually better.
            </P>
            <P>
              When a result surprises you, open the trace and read the node that made the decision. The answer is often
              in the evidence coverage or the passage ranking.
            </P>
          </section>

          <section>
            <H2 id="observability">Observability</H2>
            <P>
              Every execution records a trace: total, retrieval, rerank and generation latency, the models and
              configuration used, candidate and evidence counts, retry count, the outcome, and the ordered node list with
              per-node duration and the transition each node took. Assistant, Studio and Evaluation runs all write
              traces. Statuses: <Code>ok</Code>; <Code>warning</Code>, which means the LLM fell back to the extractive
              answer (the reason is shown); <Code>error</Code>, which means the run or a node failed. Averages and the
              retry total on the Observability page cover the latest 100 traces. Traces never store chunk text or the
              API key.
            </P>
          </section>

          <section>
            <H2 id="configuration">Configuration reference</H2>
            <div className="mt-2 overflow-hidden rounded-lg border border-border">
              <table className="w-full border-collapse text-left">
                <thead className="bg-muted/50">
                  <tr>
                    <th className="kf-label px-3 py-2 text-[9px]">Setting</th>
                    <th className="kf-label px-3 py-2 text-[9px]">Default</th>
                    <th className="kf-label px-3 py-2 text-[9px]">Effect</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    ["chunking_strategy", "recursive", "How documents are split at index time"],
                    ["chunk_size", "800", "Characters per chunk (200 to 4000)"],
                    ["chunk_overlap", "120", "Characters carried into the next chunk (below the size)"],
                    ["embedding_model", "hashed-128", "Default for new knowledge bases, in the dialog and the API. hashed-128 (heuristic), semantic-minilm or semantic-bge (neural, need the ml package)"],
                    ["filters", "none", "Documents, section text (contains, ignores case) and page range, applied before scoring. Text without page numbers counts as page 0"],
                    ["retrieval_method", "hybrid", "dense · bm25 · hybrid · rrf"],
                    ["top_k", "6", "Passages handed to the answer stage (1 to 50)"],
                    ["rerank", "heuristic-rerank", "none · heuristic-rerank · cross-encoder, over the first 30 candidates. Heuristic is lexical, cross-encoder is neural and needs the ml package"],
                    ["max_retries", "2", "Bounded retries when coverage is insufficient (0 to 4)"],
                    ["query_transform", "on", "Follow-up rewriting, decomposition and routing (rule-based)"],
                  ].map(([setting, value, effect]) => (
                    <tr key={setting} className="border-t border-border">
                      <td className="px-3 py-1.5 font-mono text-[10.5px] text-foreground">{setting}</td>
                      <td className="px-3 py-1.5 font-mono text-[10.5px] text-muted-foreground">{value}</td>
                      <td className="px-3 py-1.5 text-[11px] text-muted-foreground">{effect}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Chip>local embeddings</Chip>
              <Chip>selectable reranker</Chip>
              <Chip>bounded retries</Chip>
              <Chip>workspace isolated</Chip>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
