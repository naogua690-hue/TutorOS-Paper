"""Targeted regression tests for pre-OSS final fixes:
1. balance_choices() option-letter remapping in explanations (conjoined lists, A中/B中, A. digits, math-span safety).
2. draft_check explanation_answer_mismatch warning.
3. Plain-text chemistry reaction arrows (--加热-->, ==点燃==>) normalized for both Word and Typst.
"""
from docx import Document

from backend.draft_check import check_paper
from backend.print_rules import _remap_explanation_letters, balance_choices, stated_key
from backend.word_rich import _normalize_plain_chem_equations, rich_text
from tutoros_typst.compiler.escaper import compile_math


def test_remap_explanation_handles_conjoined_lists_and_chem_phrases():
    mapping = {"A": "B", "B": "D", "C": "C", "D": "A"}
    src = "A中硫和氧气反应生成二氧化硫；C、D是物理变化，B. 20N 符合题意。故选B。"
    out = _remap_explanation_letters(src, mapping)
    assert "B中硫和氧气" in out
    assert "C、A是物理变化" in out
    assert "C、C" not in out
    assert "D. 20N" in out
    assert "故选D" in out
    assert stated_key(out) == "D"


def test_remap_explanation_preserves_math_and_physical_entities():
    mapping = {"A": "C", "B": "D", "C": "A", "D": "B"}
    src = "物体A受到 $F_A = 20\\text{N}$，电流为2A，选项A正确，B错误。故选A。"
    out = _remap_explanation_letters(src, mapping)
    assert "物体A" in out
    assert "$F_A = 20\\text{N}$" in out
    assert "2A" in out
    assert "选项C正确" in out
    assert "D错误" in out
    assert "故选C" in out


def test_balance_choices_keeps_explanation_aligned_with_answer_key():
    rows = [
        {
            "stem": f"关于力学说法正确的是（{i}）",
            "options": ["选项一", "选项二", "选项三", "选项四"],
            "answers": ["B"],
            "explanation": "A中说法错误，C、D错误，B正确。故选B。",
        }
        for i in range(8)
    ]
    balance_choices(rows)
    for q in rows:
        ans = q["answers"][0]
        assert stated_key(q["explanation"]) == ans
        assert f"{ans}正确" in q["explanation"]


def test_draft_check_flags_explanation_answer_mismatch():
    doc = {
        "schema_version": "1.0",
        "meta": {"title": "测试卷", "subject": "physics"},
        "sections": [
            {
                "id": "sec1",
                "title": "一、选择题",
                "type": "choice",
                "groups": [
                    {
                        "id": "grp1",
                        "questions": [
                            {
                                "id": "q1",
                                "qtype": "choice",
                                "stem": "下列正确的是",
                                "options": [
                                    {"key": "A", "text": "甲"},
                                    {"key": "B", "text": "乙"},
                                    {"key": "C", "text": "丙"},
                                    {"key": "D", "text": "丁"},
                                ],
                                "answers": ["A"],
                                "explanation": "C正确。故选C。",
                                "points": 3,
                            }
                        ],
                    }
                ],
            }
        ],
    }
    report = check_paper(doc)
    codes = [item["code"] for item in report.get("issues", [])]
    assert "explanation_answer_mismatch" in codes


def test_plain_chem_arrow_normalized_for_word_and_typst():
    src = "加热高锰酸钾：2KMnO4 --加热--> K2MnO4 + MnO2 + O2↑，用于制取氧气。"
    norm = _normalize_plain_chem_equations(src)
    assert "--加热-->" not in norm
    assert r"\xrightarrow{\text{加热}}" in norm
    assert r"\mathrm{O}_2\uparrow" in norm
    # Verify Word OMML rendering has zero bare '$' and creates oMath element
    d = Document()
    p = d.add_paragraph()
    rich_text(p, src)
    assert "$" not in p.text
    assert "--加热-->" not in p.text
    assert "oMath" in p._p.xml
    # Verify Typst math conversion succeeds on the normalized expression
    inner = norm.split("$")[1]
    typ = compile_math(inner, "latex")
    assert "arrow.r" in typ
    assert "加热" in typ
