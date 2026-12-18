"""Benchmark the embedding models on fixtures/paraphrase (10 chunks, 6 questions). Dense cosine search in memory:
no database, so "ingest" means model load + embedding the chunks (no parsing, chunking or DB writes).

    cd backend
    python scripts/benchmark_embeddings.py          # real models (needs the ml extra and downloads)
    python scripts/benchmark_embeddings.py --fake   # FAKE encoder: checks the script only

Writes var/BENCHMARK.md (git-ignored). Each model runs in its own process so its peak memory is not mixed with another's."""

import argparse
import json
import math
import platform
import statistics
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.services.rag.embeddings import REGISTRY, EmbeddingRegistry  # noqa: E402
from app.services.rag.metrics import ndcg_at_k  # noqa: E402

FIXTURE = ROOT / "fixtures" / "paraphrase"
ROUNDS = 20  # latency samples = ROUNDS x number of questions


def load_fixture() -> tuple[dict[str, str], list[dict]]:
    """({chunk id: text}, questions). One `## id` section of document.md = one chunk."""
    chunks = {}
    for section in (FIXTURE / "document.md").read_text(encoding="utf-8").split("\n## ")[1:]:
        chunk_id, _, body = section.partition("\n")
        chunks[chunk_id.strip()] = body.strip()
    questions = json.loads((FIXTURE / "questions.json").read_text(encoding="utf-8"))["questions"]
    return chunks, questions


def rank(query: list[float], ids: list[str], vectors: list[list[float]]) -> list[str]:
    """Chunk ids by cosine (vectors are already L2-normalised), best first, ties by id."""
    scores = {i: sum(a * b for a, b in zip(query, v)) for i, v in zip(ids, vectors)}
    return sorted(ids, key=lambda i: (-scores[i], i))


class PeakRss:
    """Peak resident memory of this process while the block runs: psutil sampling, else the Unix high-water mark."""

    def __enter__(self):
        self.mb, self._stop, self._thread = None, threading.Event(), None
        try:
            import psutil
        except ImportError:
            return self
        process = psutil.Process()

        def sample():
            while True:
                self.mb = max(self.mb or 0.0, process.memory_info().rss / 2**20)
                if self._stop.wait(0.01):
                    return

        self._thread = threading.Thread(target=sample, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        if self._thread:
            self._stop.set()
            self._thread.join()
            return
        try:
            import resource
        except ImportError:  # Windows without psutil
            return
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        self.mb = peak / (2**20 if sys.platform == "darwin" else 1024)


def measure(model_id: str, fake: bool) -> dict:
    factory = None
    if fake:
        from tests.fakes import FakeEncoder

        factory = lambda spec: FakeEncoder(spec.dims)  # noqa: E731
    registry = EmbeddingRegistry(factory)
    chunks, questions = load_fixture()
    ids = list(chunks)

    with PeakRss() as memory:
        start = time.perf_counter()
        vectors = registry.embed_documents(model_id, [chunks[i] for i in ids]).vectors
        ingest_s = time.perf_counter() - start

    registry.embed_query(model_id, questions[0]["question"])  # warm-up, not timed
    latencies, ndcg = [], []
    for round_no in range(ROUNDS):
        for question in questions:
            start = time.perf_counter()
            ranked = rank(registry.embed_query(model_id, question["question"]).vector, ids, vectors)
            latencies.append((time.perf_counter() - start) * 1000)
            if round_no == 0:
                relevant = set(question["relevant"])
                ndcg.append(ndcg_at_k([i in relevant for i in ranked], len(relevant), 5))
    latencies.sort()
    return {
        "ingest_s": ingest_s,
        "median_ms": statistics.median(latencies),
        "p95_ms": latencies[math.ceil(0.95 * len(latencies)) - 1],  # nearest rank
        "peak_mb": memory.mb,
        "ndcg5": statistics.mean(ndcg),
    }


def run_isolated(model_id: str, fake: bool) -> dict:
    command = [sys.executable, str(Path(__file__).resolve()), "--one", model_id] + (["--fake"] if fake else [])
    done = subprocess.run(command, capture_output=True, text=True, cwd=BACKEND)
    if done.returncode != 0:
        lines = done.stderr.strip().splitlines()
        return {"error": "\n".join(lines[-6:]) or f"exit code {done.returncode}"}
    return json.loads(done.stdout.strip().splitlines()[-1])


def report(results: dict[str, dict], fake: bool) -> str:
    chunks, questions = load_fixture()
    out = ["# Embedding benchmark", ""]
    if fake:
        out += ["**FAKE RUN. The semantic models were replaced by a pseudo-random FakeEncoder. These numbers only show "
                "that the script runs. Do not quote them or put them in the README.**", ""]
    out += [f"Run {date.today().isoformat()} on {platform.system()} {platform.machine()}, Python "
            f"{platform.python_version()}. Fixture: {len(chunks)} chunks, {len(questions)} hand-labelled questions.", "",
            "| model | ingest (s) | query median (ms) | query p95 (ms) | peak RSS (MB) | nDCG@5 |",
            "|---|---|---|---|---|---|"]
    errors = []
    for model_id, r in results.items():
        name = model_id
        if fake:
            name += " (FAKE run)" if REGISTRY[model_id].family == "hashed" else " (FAKE)"
        if "error" in r:
            out.append(f"| {name} | NOT MEASURED | | | | |")
            errors += [f"`{model_id}` failed:", "", "```", r["error"], "```", ""]
            continue
        peak = "not measured" if r["peak_mb"] is None else f"{r['peak_mb']:.0f}"
        out.append(f"| {name} | {r['ingest_s']:.3f} | {r['median_ms']:.2f} | {r['p95_ms']:.2f} | {peak} | {r['ndcg5']:.4f} |")
    out += ["", *errors,
            "- Ingest is model load plus embedding the chunks, in memory. It excludes parsing, chunking and database "
            "writes. A first run also includes the model download, so run twice and keep the second.",
            f"- Query latency is query embedding plus cosine ranking, {ROUNDS} rounds, after one warm-up query.",
            "- Peak RSS is the whole Python process during ingestion, not the model alone.",
            "- nDCG@5 is dense search only, averaged over the questions. The fixture is tiny and written to test "
            "paraphrases, so it is not a general quality measure.",
            "- `hashed-128` is a heuristic (feature hashing), not a neural model."]
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fake", action="store_true", help="use the FakeEncoder; output is labelled FAKE")
    parser.add_argument("--one", choices=list(REGISTRY), help=argparse.SUPPRESS)  # child process
    args = parser.parse_args()
    if args.one:
        print(json.dumps(measure(args.one, args.fake)))
        return 0
    results = {model_id: run_isolated(model_id, args.fake) for model_id in REGISTRY}
    text = report(results, args.fake)
    print(text)
    target = ROOT / "var" / "BENCHMARK.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"Wrote {target}")
    return 1 if any("error" in r for r in results.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
