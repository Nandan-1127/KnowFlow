"""Judge prompt builder and score parser (legacy evaluation.js judge). NOT wired into Evaluation yet.
The score is an LLM opinion on a 1-5 scale, not a measurement."""

import math
from dataclasses import dataclass

from app.services.llm.errors import JudgeParseError
from app.services.llm.jsonparse import extract_json_object
from app.services.llm.prompts import build_judge_messages  # noqa: F401  (re-exported)

SCORE_MIN, SCORE_MAX = 1.0, 5.0
ANSWER_CHARS, REASON_CHARS = 900, 300  # legacy truncation


@dataclass(frozen=True)
class JudgeResult:
    answer: str
    score: float  # clamped to 1..5
    reason: str


def parse_judge_output(text: str) -> JudgeResult:
    data = extract_json_object(text)
    if data is None:
        raise JudgeParseError("The judge reply is not a JSON object.")
    raw = data.get("score")
    if isinstance(raw, str):
        try:
            raw = float(raw.strip())
        except ValueError:
            raw = None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        raise JudgeParseError("The judge reply has no numeric score.")
    return JudgeResult(answer=str(data.get("answer") or "")[:ANSWER_CHARS],
                       score=min(SCORE_MAX, max(SCORE_MIN, float(raw))),
                       reason=str(data.get("reason") or "")[:REASON_CHARS])
