import json
import os
from pathlib import Path

import pytest

from backend.quality.checks import check_paper
from backend.quality.vocabulary import roots, vocabulary_leaks
from backend.structured import unpack


@pytest.mark.parametrize("base,form", [
    ("gift", "gift"), ("gift", "Gifts"), ("visit", "visited"), ("watch", "watches"),
    ("write", "written"), ("swim", "swimming"), ("stop", "stopped"),
    ("big", "bigger"), ("happy", "happiest"), ("careful", "carefully"),
    ("friend", "friendly"), ("study", "studies"), ("make", "making"),
    ("carry", "carried"), ("decide", "decision"), ("buy", "bought"),
])
def test_variants(base, form):
    assert roots(base) & roots(form)


def test_order_scope_and_stopwords():
    def section(kind, passage="", answers=None):
        return {"section_type": kind, "groups": [{"passage_body": passage,
                "questions": [{"answers": answers or []}]}]}

    doc = {"meta": {"subject_id": "english"}, "sections": [
        section("fill", answers=["gift"]), section("task_reading", "A gift with a postcard."),
        section("grammar", answers=["gift"]), section("word_bank", answers=["with", "card", "gifts"]),
        section("cloze", "Carefully"), section("fill", answers=["careful"]),
    ]}
    assert [(h.number, h.target) for h in vocabulary_leaks(doc)] == [(4, "gifts"), (6, "careful")]
    doc["meta"]["subject_id"] = "chinese"
    assert not vocabulary_leaks(doc)


def test_fragment_returns_local_avoid_list():
    raw = json.dumps({"sections": [{"name": "单词拼写", "type": "fill", "points": 1,
        "questions": [{"stem": "They ___ yesterday.", "answer": "visited", "explanation": "过去式"}]}]})
    assert unpack(raw, {"fragment": True, "priorPassages": "Visit us."})["vocabulary_leaks"] == ["visit", "visited"]
    assert "vocabulary_leaks" not in unpack(raw, {"fragment": True, "priorPassages": "Run."})


@pytest.mark.skipif(not os.getenv("PAPER_PROBE_C"), reason="optional private probe")
def test_probe():
    path = Path(os.environ["PAPER_PROBE_C"])
    paper = json.loads((path / "paper.json").read_text("utf8"))
    hits = [i for i in check_paper(paper)["issues"] if i["code"] == "vocabulary_leak"]
    assert [i["question_no"] for i in hits if i["level"] == "warning"] == [41, 43, 46, 48, 50]
    prior = " ".join(g["passage_body"] for s in paper["sections"][:3] for g in s["groups"])
    units = json.loads((path / "raw_response.json").read_text("utf8"))["units"]
    assert [unpack(u["content"], {"fragment": True, "priorPassages": prior})["vocabulary_leaks"]
            for u in units[3:5]] == [["buy", "really"], ["cooked", "laughed", "put"]]
