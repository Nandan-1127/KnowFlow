"""assess_evidence edge cases beyond test_retrieval_parity.py: top-3 window, score precedence, thresholds. Pure, no DB."""

from app.services.rag.evidence import assess_evidence
from app.services.rag.text import tokenize

QUERY = "alpha bravo charlie delta"  # four distinct, non-stopword tokens


def test_query_really_has_four_terms():
    assert len(tokenize(QUERY)) == 4  # the threshold tests below rely on this


def test_only_the_top_three_texts_count_for_coverage():
    filler = {"text": "nothing relevant", "score": 0.1}
    inside = assess_evidence([filler, filler, {"text": "alpha", "score": 0.1}], "alpha")
    outside = assess_evidence([filler, filler, filler, {"text": "alpha", "score": 0.1}], "alpha")
    assert inside["coverage"] == 1 and outside["coverage"] == 0
    assert outside["evidence_count"] == 4  # the count still includes every item


def test_second_branch_needs_both_score_and_coverage():
    one_of_four = "alpha"  # coverage 0.25, below the 0.55 branch
    assert assess_evidence([{"text": one_of_four, "score": 0.3}], QUERY)["sufficient"] is True
    assert assess_evidence([{"text": one_of_four, "score": 0.2999}], QUERY)["sufficient"] is False
    assert assess_evidence([{"text": "unrelated", "score": 0.9}], QUERY)["sufficient"] is False  # coverage 0


def test_coverage_alone_is_enough_at_the_first_threshold():
    out = assess_evidence([{"text": "alpha bravo charlie", "score": 0.0}], QUERY)  # 3 of 4 = 0.75
    assert out["coverage"] == 0.75 and out["sufficient"] is True


def test_rerank_score_of_zero_still_wins_over_score():
    out = assess_evidence([{"text": "alpha", "score": 0.9, "rerank_score": 0.0}], QUERY)
    assert out["top_score"] == 0 and out["sufficient"] is False  # 0 is a real value, not "missing"


def test_missing_scores_and_none_text_do_not_crash():
    out = assess_evidence([{"text": None}], "alpha")
    assert out == {"top_score": 0, "coverage": 0, "sufficient": False, "evidence_count": 1}
    assert assess_evidence([{"text": "alpha", "score": None}], "alpha")["sufficient"] is True  # coverage 1


def test_matching_is_by_substring_and_case_insensitive():
    out = assess_evidence([{"text": "ALPHABET soup", "score": 0.0}], "alpha")
    assert out["coverage"] == 1  # documented heuristic: the term only has to appear inside a word
