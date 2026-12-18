"""extract_json_object edge cases (model answer parsing) beyond test_llm_answer.py. Pure, no DB."""

import pytest

from app.services.llm.jsonparse import extract_json_object


@pytest.mark.parametrize("text, expected", [
    ('```json\n{"a": 1}\n```', {"a": 1}),
    ('```\n{"a": 1}\n```', {"a": 1}),
    ('Sure! Here you go: {"answer": "x", "citations": [1]} Hope that helps.', {"answer": "x", "citations": [1]}),
    ('```json\n{"a": 1}\n``` thanks', {"a": 1}),  # closing fence followed by chatter: found by the scan
    ('x {"a": {"b": 2}} y', {"a": {"b": 2}}),  # the outer object, not the inner one
    ('{"a": 1} {"b": 2}', {"a": 1}),  # the first object wins
    ('{not json} then {"ok": true}', {"ok": True}),  # a broken brace is skipped
    ('{"a": "}{"}', {"a": "}{"}),  # braces inside a string
    ('[{"a": 1}]', {"a": 1}),  # documented as "first object found", even inside a list
])
def test_finds_the_first_object(text, expected):
    assert extract_json_object(text) == expected


@pytest.mark.parametrize("text", ["", "   ", "no json here", '{"a": 1', "{'a': 1}", '"just a string"', "42", None, 123,
                                  b'{"a": 1}'])
def test_returns_none_and_never_raises(text):
    assert extract_json_object(text) is None
