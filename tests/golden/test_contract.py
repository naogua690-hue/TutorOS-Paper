import json
from pathlib import Path

import pytest

from backend.draft_check import effective_question_score
from backend.stem_verifier import _iter_questions
from backend.text_parser import parse_paste_text

cases = json.loads(Path(__file__).with_name("w1.json").read_text(encoding="utf8"))


@pytest.mark.parametrize("case", cases["paste"])
def test_paste(case):
    header = "大题：" + case["title"] + "|general|5" + case["eol"]
    body = case["eol"].join(["1. " + case["stem"], "答案：" + case["answer"], "评分：" + case["rubric"]])
    parsed = parse_paste_text(header + body)
    sec = parsed["draft"]["sections"][0]
    q = sec["groups"][0]["questions"][0]
    assert (sec["title"], sec["score_each"]) == (case["title"], 5)
    assert (q["stem"], q["answers"], q["rubric"]) == (case["stem"], case["answers"], case["items"])
    assert q["span"] == {"source_id": "src_1", "start": len(header), "end": len(header + body)}
    assert parsed["summary"]["original_numbers"] == [1]
    assert not parsed["draft"]["unparsed_blocks"]


@pytest.mark.parametrize("points,each,parts,expected", cases["scores"])
def test_scores(points, each, parts, expected):
    q = {"points_value": points, "subparts": [{"points_value": x} for x in parts]}
    sec = {"score_each": each, "groups": [{"questions": [q]}]}
    assert effective_question_score(q, sec)[0] == expected
    assert next(_iter_questions({"sections": [sec]}))["points"] == expected
