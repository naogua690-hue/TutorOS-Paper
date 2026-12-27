"""Attempt 13 seal regression tests (Python side):
1. P0 pre-export blocking on /api/papers/{id}/export (allow_unready=false vs true)
2. Math degree symbol ($^\\circ$, $^{\\circ}$, ^\\circ, \\^\\circ) zero bare code in DOCX & PDF
3. Science Q28/Q29 balanced height & Q23-Q26 inline-blank/open-subpart layout
4. English gates: zero duplicate_stem on passage slots, Word bank parsing, essay_scaffold_missing P1
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient

from backend import draft_check, main as main_mod, math_omml, print_rules, stem_verifier
from backend.docx_helpers import normalize_degree_notation
from backend.render_pdf import render_locked_document
from backend.render_word import render_word_bytes
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


def _make_doc(paper_id: str, subject_id: str, raw: str) -> dict:
    doc = parse_paste_text(raw, subject_id=subject_id)["draft"]
    doc["meta"]["id"] = paper_id
    doc["meta"]["subject_id"] = subject_id
    doc["meta"]["print_profile"] = {"preset": "a4_1", "show_binding_line": False}
    return doc


# ---------------------------------------------------------------------------
# 1. P0 Pre-Export Real Blocking (/api/papers/{paper_id}/export)
# ---------------------------------------------------------------------------


def test_p0_export_blocked_by_default_and_allowed_with_allow_unready(tmp_path: Path):
    app = main_mod.create_app(data_dir=tmp_path)
    client = TestClient(app)

    raw_missing_fig = (
        "标题：八上数学缺图拦截测试\n"
        "大题：一、解答题 | 解答题 | 10\n"
        "1. 计算 $2 + 3$ 的值。\n"
        "答案：5\n"
        "解析：基本加法。\n"
        "2. 如图，在 Rt△ABC 中，∠C=90°，AC=6，BC=8，求 AB 的长。\n"
        "答案：10\n"
        "解析：勾股定理。\n"
    )
    doc = _make_doc("p13_missing_fig", "math", raw_missing_fig)
    created = client.post("/api/papers", json=doc).json()["document"]
    pid = created["meta"]["id"]
    rev = created["meta"]["revision"]
    digest = created["meta"]["version_digest"]

    base_req = {
        "revision": rev,
        "version_digest": digest,
        "audience": "student",
        "format": "word",
        "print_profile": {"preset": "a4_1", "show_binding_line": False},
    }

    # Default export (allow_unready omitted / false) MUST return 422 structured block
    resp_blocked = client.post(f"/api/papers/{pid}/export", json=base_req)
    assert resp_blocked.status_code == 422
    payload = resp_blocked.json()
    assert payload["error_code"] == "unready_questions_blocked"
    assert payload["unready_question_nos"] == [2]
    assert len(payload["unready_items"]) == 1
    assert payload["unready_items"][0]["code"] == "missing_diagram"

    # A bare flag cannot acknowledge blockers the user never saw.
    assert client.post(f"/api/papers/{pid}/export", json={**base_req, "allow_unready": True}).status_code == 422
    resp_draft = client.post(
        f"/api/papers/{pid}/export",
        json={**base_req, "allow_unready": True, "acknowledged_unready": payload["unready_items"]},
    )
    assert resp_draft.status_code == 200
    assert resp_draft.headers.get("X-Paper-Unready-Draft") == "true"
    assert resp_draft.headers.get("X-Paper-Unready-Questions") == "[2]"
    assert zipfile.ZipFile(io.BytesIO(resp_draft.content)).testzip() is None

    # Preview remains non-blocked so teachers can inspect while fixing
    resp_preview = client.post(
        f"/api/papers/{pid}/preview",
        json={
            "revision": rev,
            "version_digest": digest,
            "audience": "student",
            "print_profile": {"preset": "a4_1", "show_binding_line": False},
        },
    )
    assert resp_preview.status_code == 200
    assert resp_preview.content.startswith(b"%PDF-")


def test_p0_export_blocks_missing_table_and_allows_normal_no_figure_paper(tmp_path: Path):
    app = main_mod.create_app(data_dir=tmp_path)
    client = TestClient(app)

    raw_missing_table = (
        "标题：缺表拦截测试\n"
        "大题：一、简答题 | 简答题 | 6\n"
        "1. 根据下表数据，分析温度变化规律。\n"
        "答案：逐渐升高\n"
        "解析：略。\n"
    )
    doc_tbl = _make_doc("p13_missing_tbl", "zj_science", raw_missing_table)
    created_tbl = client.post("/api/papers", json=doc_tbl).json()["document"]
    resp_tbl = client.post(
        f"/api/papers/{created_tbl['meta']['id']}/export",
        json={
            "revision": created_tbl["meta"]["revision"],
            "version_digest": created_tbl["meta"]["version_digest"],
            "audience": "student",
            "format": "word",
            "print_profile": {"preset": "a4_1", "show_binding_line": False},
        },
    )
    assert resp_tbl.status_code == 422
    assert resp_tbl.json()["error_code"] == "unready_questions_blocked"
    assert resp_tbl.json()["unready_items"][0]["code"] == "missing_table"

    # Normal text-only paper without figure/table references MUST NOT be blocked
    raw_ok = (
        "标题：常规无图卷\n"
        "大题：一、填空题 | 填空题 | 3\n"
        "1. 声音在真空中____传播。\n"
        "答案：不能\n"
        "解析：声音传播需要介质。\n"
    )
    doc_ok = _make_doc("p13_ok", "zj_science", raw_ok)
    created_ok = client.post("/api/papers", json=doc_ok).json()["document"]
    resp_ok = client.post(
        f"/api/papers/{created_ok['meta']['id']}/export",
        json={
            "revision": created_ok["meta"]["revision"],
            "version_digest": created_ok["meta"]["version_digest"],
            "audience": "student",
            "format": "word",
            "print_profile": {"preset": "a4_1", "show_binding_line": False},
        },
    )
    assert resp_ok.status_code == 200
    assert resp_ok.headers.get("X-Paper-Unready-Draft") is None


# ---------------------------------------------------------------------------
# 2. Math degree symbol ($^\circ$, $^{\circ}$, ^\circ, \^\circ) zero bare code
# ---------------------------------------------------------------------------


def test_math_degree_notation_normalized_everywhere_in_docx_and_pdf():
    assert normalize_degree_notation(r"______$^\circ$") == "______°"
    assert normalize_degree_notation(r"______$^{\circ}$") == "______°"
    assert normalize_degree_notation(r"$\angle A = 50^\circ$，$60\^\circ$，$45^{\circ}$") == r"$\angle A = 50°$，$60°$，$45°$"
    # Direct OMML equation call with isolated ^\circ must not raise ValueError
    omml_el = math_omml.equation(r"^\circ")
    assert "°" in "".join(omml_el.itertext())
    omml_el2 = math_omml.equation(r"\angle C = 90^\circ")
    assert "°" in "".join(omml_el2.itertext())
    assert "circ" not in "".join(omml_el2.itertext())

    raw = (
        "标题：角度规范测试卷\n"
        "大题：一、填空题 | 填空题 | 3\n"
        r"1. 在 $\triangle ABC$ 中，$\angle A=50^\circ$，$\angle B=60^\circ$，则 $\angle C=$______$^\circ$。" + "\n"
        "答案：70\n"
        r"解析：三角形内角和为 $180^\circ$，故 $\angle C=180^{\circ}-50^\circ-60\^\circ=70^\circ$。" + "\n"
        r"2. 等腰三角形的顶角为 $40^{\circ}$，则它的底角为______$^{\circ}$。" + "\n"
        "答案：70\n"
        r"解析：底角为 $\frac{180^\circ-40^\circ}{2}=70^\circ$。" + "\n"
    )
    doc = _make_doc("p13_deg", "math", raw)
    doc["meta"].update(revision=1, version_digest="a" * 64, updated_at="2026-12-25T00:00:00Z")

    for audience in ("student", "teacher"):
        mat = to_material(doc, audience=audience)
        docx_bytes = render_word_bytes(mat, audience)
        with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
            assert zf.testzip() is None
            xml = zf.read("word/document.xml").decode("utf-8")
        assert r"\circ" not in xml
        assert "$^" not in xml
        assert "°" in xml

        rendered_pdf = render_locked_document(
            doc,
            audience=audience,
            fmt="pdf",
            preset="a4_1",
            show_binding_line=False,
        )
        assert rendered_pdf.content.startswith(b"%PDF-")


# ---------------------------------------------------------------------------
# 3. Science Q28/Q29 balanced height & Q23-Q26 inline-blank/open-subpart layout
# ---------------------------------------------------------------------------


def test_science_q28_q29_and_experiment_subpart_layout():
    sci = print_rules.print_profile("zj_science")

    # Pure inline-blank subpart with parenthetical hints and trailing score/unit boilerplate -> True
    assert print_rules.is_inline_blank_only_text(
        "滑片应向阻值______（选填“变大”或“变小”）方向移动。本题4分，计算需带单位。"
    )
    assert print_rules.is_inline_blank_only_text(
        "平放时砖对水平地面的压力为______N，压强为______Pa。（提示：g取10N/kg）"
    )

    # Q28/Q29 pattern: qualitative open subpart with trailing '本题6分，计算需带单位。' must NOT emit '解：'
    q28 = {
        "section_title": "综合应用题",
        "stem": "浙江某地修建生态护坡，采用空心砖。",
        "points_value": 6,
        "payload": {
            "subparts": [
                {"text": "（1）压强公式p=______；单位是______。"},
                {"text": "（2）平放时砖对水平地面的压力为______N，压强为______Pa。"},
                {"text": "（3）若将砖侧放，接触面积变小，对地面的压强将______（选填“变大”“变小”或“不变”）；请举一例说明增大受力面积减小压强的应用。本题6分，计算需带单位。"},
            ]
        },
    }
    q29 = {
        "section_title": "综合应用题",
        "stem": "小明为教室设计一个简易调光台灯模型。",
        "points_value": 6,
        "payload": {
            "subparts": [
                {"text": "（1）当滑动变阻器接入电阻为0时，通过灯泡的电流为______A。"},
                {"text": "（2）当滑动变阻器接入电阻为5Ω时，通过灯泡的电流为______A。"},
                {"text": "（3）滑动变阻器接入电阻增大时，通过灯泡的电流将______；请说明滑动变阻器在电路中的作用。本题6分，计算需带单位。"},
            ]
        },
    }
    assert print_rules.answer_area(q28, "solution", sci) == ("lines", 3)
    assert print_rules.answer_area(q29, "solution", sci) == ("lines", 3)

    # Experiment Q23 pattern: 3 inline blanks + 1 brief open analysis subpart -> crisp 3 lines (not 5)
    q23 = {
        "section_title": "实验探究题",
        "stem": "为探究声音的音调与什么因素有关：",
        "points_value": 10,
        "payload": {
            "subparts": [
                {"text": "（1）音调高低是通过观察钢尺______来反映的，这种研究方法是______法。"},
                {"text": "（2）保持伸出长度不变，说明响度与______有关。"},
                {"text": "（3）若钢尺伸出桌面长度越长，音调越______。"},
                {"text": "（4）有同学认为“只要钢尺振动，就一定能听到声音”，请分析该说法是否合理，并说明理由。本题10分，开放分析需写出依据。"},
            ]
        },
    }
    area23, rows23 = print_rules.answer_area(q23, "short_answer", sci)
    assert area23 == "lines"
    assert rows23 == 3
    assert print_rules.part_lines(q23["payload"]["subparts"], rows23) == [0, 0, 0, 3]

    # Genuine calculation subpart gets working ('解：') with >= 4 rows so it is never squeezed to ~1cm
    q31 = {
        "section_title": "综合应用题",
        "stem": "浙江某地搭建浮桥。",
        "points_value": 8,
        "payload": {
            "subparts": [
                {"text": "（1）每个浮筒漂浮时受到的浮力为______N。"},
                {"text": "（2）每个浮筒最多可承载多少千克的物体？请写出计算过程。"},
                {"text": "（3）请从结构稳定性角度提出一条改进建议，并说明理由。本题8分。"},
            ]
        },
    }
    area31, rows31 = print_rules.answer_area(q31, "solution", sci)
    assert area31 == "working"
    assert rows31 >= 7
    alloc31 = print_rules.part_lines(q31["payload"]["subparts"], rows31)
    assert alloc31[0] == 0
    assert alloc31[1] >= 4
    assert alloc31[2] >= 3


# ---------------------------------------------------------------------------
# 4. English gates: zero duplicate_stem on passage slots, Word bank, essay scaffold
# ---------------------------------------------------------------------------


def test_english_passage_slots_no_duplicate_stem_word_bank_and_essay_scaffold():
    raw = (
        "标题：八上英语门禁回归测试\n"
        "大题：一、完形填空 | 完形填空 | 1\n"
        "材料：\n"
        "Tom was (1)____ a song and (2)____ happy.\n"
        "材料结束\n"
        "1. Choose the best word for the blank (1).\n"
        "A. sing\nB. singing\nC. sang\nD. sings\n"
        "答案：B\n解析：过去进行时。\n"
        "2. Choose the best word for the blank (2).\n"
        "A. feel\nB. feels\nC. felt\nD. feeling\n"
        "答案：C\n解析：一般过去时。\n"
        "组结束\n"
        "大题：二、词汇运用A选词填空 | 选词填空 | 1\n"
        "材料：\n"
        "Word bank: month, practise, skill, strong, early, parent, choose, careful, health, before\n"
        "Jack wanted to get (3)____ every (4)____.\n"
        "材料结束\n"
        "3. 用方框中所给词的适当形式填空 (3)。\n"
        "答案：stronger\n解析：比较级。\n"
        "4. 用方框中所给词的适当形式填空 (4)。\n"
        "答案：month\n解析：单数名词。\n"
        "组结束\n"
        "大题：三、语法填空 | 语法填空 | 1\n"
        "材料：\n"
        "Last Sunday, we (5)____ (climb) a hill and it (6)____ (be) warm.\n"
        "材料结束\n"
        "5. 语法填空 (5)。\n"
        "答案：climbed\n解析：一般过去时。\n"
        "6. 语法填空 (6)。\n"
        "答案：was\n解析：一般过去时。\n"
        "组结束\n"
        "大题：四、书面表达 | 书面表达 | 20\n"
        "7. 假设你是李华，请给笔友Peter写一封邮件介绍健康习惯。词数80左右，邮件开头和结尾已给出，不计入总词数。\n"
        "答案：Dear Peter, I hope you are well.\n"
        "解析：范文略。\n"
    )
    doc = _make_doc("p13_eng", "english", raw)

    # Word bank parsed from English 'Word bank:' header
    wb_grp = doc["sections"][1]["groups"][0]
    assert len(wb_grp.get("word_bank") or []) == 10
    assert wb_grp["word_bank"][0] == "month"
    assert draft_check.extract_group_word_bank(wb_grp) == wb_grp["word_bank"]

    # Also verify legacy doc with word_bank=None still extracts 10 words
    legacy_grp = {"passage_body": wb_grp["passage_body"], "word_bank": None}
    assert len(draft_check.extract_group_word_bank(legacy_grp)) == 10

    # draft_check: ZERO duplicate_stem false positives, 1 essay_scaffold_missing warning on Q7
    dc = draft_check.check_paper(doc)
    assert dc["errors"] == []
    assert [w for w in dc["warnings"] if w["code"] == "duplicate_stem"] == []
    scaffold_warns = [w for w in dc["warnings"] if w["code"] == "essay_scaffold_missing"]
    assert len(scaffold_warns) == 1
    assert scaffold_warns[0]["question_no"] == 7

    # stem_verifier: P1 essay_scaffold_missing on Q7
    sv = stem_verifier.verify_deterministic_gates(doc)
    assert any(i["severity"] == "P1" and i["code"] == "essay_scaffold_missing" and i["question_no"] == 7 for i in sv["issues"])

    # When actual English opening scaffold IS present, essay_scaffold_missing MUST NOT trigger
    doc_with_scaffold = json.loads(json.dumps(doc, ensure_ascii=False))
    doc_with_scaffold["sections"][3]["groups"][0]["questions"][0]["stem"] += "\nDear Peter,\nI'm glad to hear from you. ____"
    dc2 = draft_check.check_paper(doc_with_scaffold)
    assert [w for w in dc2["warnings"] if w["code"] == "essay_scaffold_missing"] == []
