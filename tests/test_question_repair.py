"""Synthetic K12 cases shared with paper-core. AI calls always use the stub below."""
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document
from fastapi.testclient import TestClient

from backend import paper_ai
from backend.exporters.preflight import plan_export
from backend.main import create_app
from backend.quality.checks import check_paper
from backend.render_word import render_word_bytes
from backend.text_parser import parse_paste_text
from backend.to_material import to_material

SAMPLES = json.loads((Path(__file__).parent / "fixtures/k12_synthetic.json").read_text("utf-8"))
HEADERS = {"Origin": "http://testserver", "X-Paper-Action": "repair"}


def parsed(f):
    return parse_paste_text(f["text"], subject_id=f["subject"])["draft"]


@pytest.mark.parametrize("f", SAMPLES, ids=lambda f: f["case"])
def test_shared_replay(f):
    doc = parsed(f)
    report = check_paper(doc)
    assert not doc["unparsed_blocks"]
    assert report["question_count"] == 1
    assert report["total_score"] == f["points"]
    assert doc["meta"].get("minutes") == f["minutes"]
    group = doc["sections"][0]["groups"][0]
    q = group["questions"][0]
    assert len(q["answers"]) == f["answers"]
    assert len(q["rubric"]) == f["rubric"]
    issues = {i["code"] for i in report["issues"]}
    blocked = {i["code"] for i in plan_export(doc)["unready_items"]}
    case = f["case"]
    if case == "6A":
        assert {"declared_total_score_mismatch", "missing_diagram", "subpart_score_sum_mismatch"} <= blocked
    else:
        assert not blocked
    if case == "1B":
        assert group["passage_body"].count("____") == 7 and not issues
    if case == "3B":
        assert len(q["subparts"]) == 5 and "subpart_answer_count_mismatch" in issues
    if case in {"2B", "6B"}:
        assert "\n" in q["answers"][0] and q["explanation"]
    if case == "6B":
        teacher = Document(io.BytesIO(render_word_bytes(to_material(doc, "teacher"), "teacher")))
        lines = [p.text for p in teacher.paragraphs if p.style.name == "TOSCriterion"]
        assert lines[-4:] == q["rubric"]
        assert all(line.count("分") == 1 for line in lines[-4:])
    if case in {"5A", "5B"}:
        teacher = Document(io.BytesIO(render_word_bytes(to_material(doc, "teacher"), "teacher")))
        lines = [p.text for p in teacher.paragraphs if p.style.name == "TOSCriterion"]
        if case == "5A":
            assert len(lines) == f["rubric"] and all(line.startswith("•") for line in lines)
        else:
            assert lines == ["一类（18—20分）　细节生动；语言流畅", "二类（12—17分）　内容具体", "三类（12分以下）　内容空泛"]


@pytest.fixture
def bridge(tmp_path, monkeypatch):
    calls = []
    reply = SimpleNamespace(content="", finish_reason="stop")

    def chat(messages, **kwargs):
        calls.append((messages, kwargs))
        return reply

    fake = SimpleNamespace(chat=chat, settings=SimpleNamespace(model="mock"))
    monkeypatch.setattr(paper_ai, "client", lambda: fake)
    return TestClient(create_app(data_dir=tmp_path)), calls, reply


def test_json_patch_direct_and_preflight_no_write(bridge, monkeypatch):
    client, calls, reply = bridge
    monkeypatch.setattr(paper_ai, "unpack", lambda *_a, **_k: pytest.fail("full-paper text round trip"))
    patch = {"answers": ["第一行\n答案：这是范文中的话。"], "rubric": ["内容；表述（20分）"]}
    reply.content = json.dumps(patch, ensure_ascii=False)
    body = {"fields": list(patch), "prompt": "仅补评分与范文"}
    assert client.post("/api/ai/repair", json=body).status_code == 403
    result = client.post("/api/ai/repair", headers=HEADERS, json=body)
    assert result.json()["patch"] == patch
    assert len(calls) == 1 and calls[0][1]["json_mode"] and not calls[0][1]["reasoning"]
    original = client.post("/api/papers", json=parsed(SAMPLES[-1])).json()["document"]
    pid = original["meta"]["id"]
    question = original["sections"][0]["groups"][0]["questions"][0]
    question.update(patch)
    assert client.post("/api/repair/check", json=original).json()["unready_items"] == []
    assert client.get("/api/papers/"+pid).json()["document"]["sections"][0]["groups"][0]["questions"][0] != question
    updated = client.put("/api/papers/"+pid, json={
        "expected_revision": original["meta"]["revision"],
        "expected_digest": original["meta"]["version_digest"], "document": original,
    })
    assert updated.status_code == 200, updated.text
    stale = client.put("/api/papers/"+pid, json={
        "expected_revision": original["meta"]["revision"],
        "expected_digest": original["meta"]["version_digest"], "document": original,
    })
    assert stale.status_code == 409
    saved = client.get("/api/papers/"+pid).json()["document"]
    assert saved["sections"][0]["groups"][0]["questions"][0] == question
    question["rubric"] = ["依据（15分）", "表达（10分）"]
    assert client.post("/api/repair/check", json=original).json()["unready_items"][0]["code"].startswith("rubric_")


@pytest.mark.parametrize("raw", [
    '{"answers":["x"],"stem":"stealth"}', '{"answers":[]}', '{"answers":[" "]}',
    '{"answers":["x"],"points_value":15}', '{"answers":["x"],"answers":["y"]}',
    '{"answers":"x"}', '{"answers":["x"]', '[]',
])
def test_reject_malformed_without_retry(bridge, raw):
    client, calls, reply = bridge
    reply.content = raw
    result = client.post("/api/ai/repair", headers=HEADERS, json={"prompt":"test","fields":["answers"]})
    assert result.status_code == 502 and len(calls) == 1


def test_truncated_or_unauthorized_fields(bridge):
    client, calls, reply = bridge
    for fields in ([], ["points_value"], ["stem"], ["answers", "options"], ["media"], ["answers"]*2):
        response = client.post("/api/ai/repair", headers=HEADERS, json={"prompt":"test", "fields":fields})
        assert response.status_code == 422
    assert not calls
    reply.finish_reason = "length"
    reply.content = '{"answers":["partial"]}'
    assert client.post("/api/ai/repair", headers=HEADERS,
                       json={"prompt":"test","fields":["answers"]}).status_code == 502
    assert len(calls) == 1


def test_p1_2_repair_normalizes_chinese_and_patch_wrapper_but_rejects_extra(bridge):
    client, calls, reply = bridge
    reply.finish_reason = "stop"
    reply.content = (
        '{"题干":"以《走廊里的掌声》为题写一篇记叙文。","答案":["参考范文正文"],'
        '"解析":"结合细节评析。","评分要点":["内容完整6分","细节生动6分","结构清晰4分","语言通顺4分"]}'
    )
    res = client.post(
        "/api/ai/repair",
        headers=HEADERS,
        json={"prompt": "test", "fields": ["stem", "answers", "explanation", "rubric"]},
    )
    assert res.status_code == 200
    assert set(res.json()["patch"]) == {"stem", "answers", "explanation", "rubric"}

    reply.content = '{"patch":{"answers":["答法一"],"explanation":"解析一"}}'
    res2 = client.post(
        "/api/ai/repair",
        headers=HEADERS,
        json={"prompt": "test", "fields": ["answers", "explanation"]},
    )
    assert res2.status_code == 200
    assert res2.json()["patch"] == {"answers": ["答法一"], "explanation": "解析一"}

    # Extra unrequested field (e.g. score/points or unrequested stem) MUST still be rejected with 502.
    reply.content = '{"答案":["A"],"解析":"B","分值":"10"}'
    res3 = client.post(
        "/api/ai/repair",
        headers=HEADERS,
        json={"prompt": "test", "fields": ["answers", "explanation"]},
    )
    assert res3.status_code == 502
    assert "多余" in res3.json()["detail"]


def test_p1_1_and_p1_3_scoring_inline_alternative_and_item_subtotals():
    from decimal import Decimal
    from backend.quality.scoring import _check_scoring_text_consistency

    # P1-1: B1 inline mutually-exclusive alternative award ("若答……也可得1分") must not double-count
    b1_rubric = [
        "答“不同意”得1分；若答“同意”并说明合理理由，也可得1分。",
        "结合表中控制变量说明理由得1分。",
        "指出实验结论适用范围得1分。",
    ]
    assert _check_scoring_text_consistency(
        expected=Decimal("3"), stem="判断是否正确", answers=["不同意"], explanation="", rubric=b1_rubric
    ) is None

    # Additive phrasing ("再得1分") must still accumulate
    additive_rubric = [
        "答出结论，得1分；若写出化学方程式，再得1分。",
        "说明理由得1分。",
    ]
    assert _check_scoring_text_consistency(
        expected=Decimal("3"), stem="分析实验", answers=["结论"], explanation="", rubric=additive_rubric
    ) is None

    # P1-3: C Q8 mixed "共2分" + "得1分" item subtotals (2+1+2+1=6) must not trigger false mismatch
    c_q8_rubric = [
        "(1) 写出正确化学方程式，共2分。",
        "(2) 指出实验现象得1分。",
        "(3) 解释原因并说明控制变量，共2分。",
        "(4) 写出结论得1分。",
    ]
    assert _check_scoring_text_consistency(
        expected=Decimal("6"), stem="实验探究", answers=["略"], explanation="", rubric=c_q8_rubric
    ) is None

    # Negative: real sum mismatch (2+1+2+2=7 != 6) must still be caught
    bad_q8_rubric = [
        "(1) 写出正确化学方程式，共2分。",
        "(2) 指出实验现象得1分。",
        "(3) 解释原因，共2分。",
        "(4) 写出结论得2分。",
    ]
    assert _check_scoring_text_consistency(
        expected=Decimal("6"), stem="实验探究", answers=["略"], explanation="", rubric=bad_q8_rubric
    ) is not None

    # Negative: wrong whole-question total ("本题共4分" on a 6-pt question) must still be caught
    bad_whole = ["本题共4分。", "(1) 得2分。", "(2) 得2分。"]
    assert _check_scoring_text_consistency(
        expected=Decimal("6"), stem="实验探究", answers=["略"], explanation="", rubric=bad_whole
    ) is not None


def test_p1_4_chemistry_xlongequal_supported_across_check_omml_and_typst():
    from backend.quality.math_syntax import check_math_syntax
    from backend.math_omml import equation
    from tutoros_typst.compiler.escaper import compile_math

    expr = r"2\mathrm{H}_2 + \mathrm{O}_2 \xlongequal{\text{点燃}} 2\mathrm{H}_2\mathrm{O}"
    assert check_math_syntax(f"${expr}$") == []
    omml = equation(expr)
    assert omml is not None
    typst_out = compile_math(expr, "latex")
    assert "xlongequal" not in typst_out
    assert "stretch" in typst_out or "=" in typst_out

    expr_heat = r"2\mathrm{KMnO}_4 \xlongequal{\triangle} \mathrm{K}_2\mathrm{MnO}_4 + \mathrm{MnO}_2 + \mathrm{O}_2\uparrow"
    assert check_math_syntax(f"${expr_heat}$") == []
    assert "xlongequal" not in compile_math(expr_heat, "latex")
