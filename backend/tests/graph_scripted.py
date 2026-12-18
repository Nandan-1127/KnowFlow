"""Python twin of tools/golden-generators/graph-scripted-retrieve.mjs: answers from fixtures/graph/, plus the same
stub answer generator as 06-graph.mjs. Invented data, no search happens."""

import json
from pathlib import Path

from app.services.graph.machine import Candidate, RetrievalResult

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
TABLE = json.loads((FIXTURES / "graph" / "scripted_retrieval.json").read_text(encoding="utf-8"))
CASES = {c["id"]: c for c in TABLE["cases"]}
GOLDEN = json.loads((FIXTURES / "golden" / "graph_golden.json").read_text(encoding="utf-8"))["cases"]


class ScriptedRetriever:
    def __init__(self, case: dict):
        self.case = case
        self.attempts: list[dict] = []
        self._config = None

    async def __call__(self, query: str, config: dict) -> RetrievalResult:
        if config is not self._config:  # one config object per attempt
            self._config = config
            self.attempts.append({"attempt": len(self.attempts), "mode": config.get("retrieval_method"),
                                  "top_k": config.get("top_k"), "queries": []})
        attempt = len(self.attempts) - 1
        self.attempts[attempt]["queries"].append(query)
        scripted = self.case["attempts"]
        if attempt >= len(scripted) or query not in scripted[attempt]:
            raise LookupError(f"no scripted result for attempt {attempt}, query {query!r}")
        rows = scripted[attempt][query]
        return RetrievalResult([Candidate(key, TABLE["chunks"][key]["text"], score) for key, score in rows],
                               self.case["pool_size"])


async def generate_answer(payload: dict) -> dict:
    evidence = payload["evidence"]
    return {"answer": "scripted answer" if evidence else "scripted reply without evidence",
            "citations": list(range(1, len(evidence) + 1)), "confidence": 0.5, "used_fallback": False}
