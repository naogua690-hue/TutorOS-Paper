"""Comprehensive pytest suite for backend/stem_verifier.py (Layers 1, 2, and 3)."""
from __future__ import annotations

import json

from backend.stem_verifier import (
    compare_blind_solve_results,
    generate_human_spot_check,
    strip_answers_for_blind_solve,
    verify_deterministic_gates,
    verify_stem_paper,
)


def _sample_clean_math_paper() -> dict:
    return {
        "meta": {
            "id": "math_8a_clean",
            "title": "八年级上册数学单元测试（满分30分）",
            "subject_id": "math",
            "grade": "八年级上",
            "declared_total_score": 30,
            "scope": {
                "forbiddenTopics": ["二次函数", "锐角三角函数（sin/cos/tan）", "圆的性质"],
            },
        },
        "sections": [
            {
                "id": "s_choice",
                "title": "选择题",
                "section_type": "choice",
                "score_each": 3,
                "groups": [
                    {
                        "id": "g_c1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q1",
                                "number": 1,
                                "qtype": "choice",
                                "stem": "已知等腰三角形两腰长为 5，底边长为 6，则其周长为（ ）",
                                "options": [
                                    {"key": "A", "text": "11"},
                                    {"key": "B", "text": "16"},
                                    {"key": "C", "text": "17"},
                                    {"key": "D", "text": "18"},
                                ],
                                "answers": ["B"],
                                "explanation": "5+5+6=16，选 B。",
                                "points_value": 3,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q2",
                                "number": 2,
                                "qtype": "choice",
                                "stem": "如图所示，在 △ABC 中，AB=AC，∠B=50°，则 ∠A 的度数为（ ）",
                                "options": [
                                    {"key": "A", "text": "50°"},
                                    {"key": "B", "text": "65°"},
                                    {"key": "C", "text": "80°"},
                                    {"key": "D", "text": "100°"},
                                ],
                                "answers": ["C"],
                                "explanation": "∠C=∠B=50°，故∠A=180°-100°=80°。",
                                "points_value": 3,
                                "subparts": [],
                                "rubric": [],
                                "media": [{"type": "svg", "svg": "<svg><polygon points='0,0 10,0 5,10'/></svg>"}],
                            },
                        ],
                    }
                ],
            },
            {
                "id": "s_fill",
                "title": "填空题",
                "section_type": "fill",
                "score_each": 4,
                "groups": [
                    {
                        "id": "g_f1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q3",
                                "number": 3,
                                "qtype": "fill",
                                "stem": "解方程 2x - 1 = 0，得 x = ____。",
                                "options": [],
                                "answers": ["1/2"],
                                "explanation": "移项得 2x=1，x=1/2。",
                                "points_value": 4,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                        ],
                    }
                ],
            },
            {
                "id": "s_sol",
                "title": "解答题",
                "section_type": "solution",
                "score_each": 10,
                "groups": [
                    {
                        "id": "g_s1",
                        "label": "几何证明与压轴探究",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q4",
                                "number": 4,
                                "qtype": "solution",
                                "stem": "如图，在 △ABC 和 △DEF 中，AB=DE，∠B=∠E，BC=EF。求证：△ABC ≌ △DEF。",
                                "options": [],
                                "answers": ["由 SAS 判定定理可得 △ABC ≌ △DEF。"],
                                "explanation": "已知两边及其夹角对应相等，满足 SAS 全等判定条件。",
                                "points_value": 10,
                                "subparts": [],
                                "rubric": ["列出对应相等三条件 6 分", "由 SAS 得出全等结论 4 分"],
                                "media": [{"type": "image", "asset_id": "fig_q4"}],
                            },
                            {
                                "id": "q5",
                                "number": 5,
                                "qtype": "solution",
                                "stem": "某同学利用如图所示装置进行实验探究：探究滑动摩擦力大小与压力大小的关系。请写出实验步骤与结论。",
                                "options": [],
                                "answers": ["保持接触面粗糙程度相同，改变砝码质量并匀速拉动弹簧测力计读数；接触面粗糙程度相同时，压力越大滑动摩擦力越大。"],
                                "explanation": "采用控制变量法。",
                                "points_value": 10,
                                "subparts": [{"stem": "（1）控制变量法说明", "points": 4}, {"stem": "（2）实验结论", "points": 6}],
                                "rubric": ["控制变量 4 分", "结论正确 6 分"],
                                "media": [{"type": "image", "asset_id": "fig_exp_q5"}],
                            },
                        ],
                    }
                ],
            },
        ],
    }


def test_layer2_clean_paper_passes_with_zero_p0_and_zero_p1():
    doc = _sample_clean_math_paper()
    res = verify_deterministic_gates(doc)
    assert res["passed"] is True
    assert res["p0_count"] == 0
    assert res["p1_count"] == 0
    assert res["issues"] == []
    assert res["summary"]["question_count"] == 5
    assert res["summary"]["computed_total_score"] == 30
    assert res["summary"]["declared_total_score"] == 30


def test_layer2_missing_diagram_triggers_p0():
    doc = _sample_clean_math_paper()
    # Remove bound SVG from q2 which says "如图所示"
    doc["sections"][0]["groups"][0]["questions"][1]["media"] = []
    res = verify_deterministic_gates(doc)
    assert res["passed"] is False
    codes = [(i["severity"], i["code"], i["question_no"]) for i in res["issues"]]
    assert ("P0", "missing_diagram", 2) in codes


def test_layer2_choice_integrity_options_duplicates_and_answer_range():
    doc = _sample_clean_math_paper()
    # Q1: only 3 options, duplicate text, invalid answer E
    q1 = doc["sections"][0]["groups"][0]["questions"][0]
    q1["options"] = [
        {"key": "A", "text": "16"},
        {"key": "B", "text": "16"},
        {"key": "B", "text": "18"},
    ]
    q1["answers"] = ["E"]

    res = verify_deterministic_gates(doc)
    assert res["passed"] is False
    found = {(i["severity"], i["code"]) for i in res["issues"]}
    assert ("P0", "insufficient_options") in found
    assert ("P0", "duplicate_option_key") in found
    assert ("P1", "duplicate_option_text") in found
    assert ("P0", "invalid_choice_answer") in found


def test_layer2_numbering_score_mismatch_and_forbidden_topics():
    doc = _sample_clean_math_paper()
    # Break numbering: 1, 2, 4, 5, 6 (missing 3)
    doc["sections"][1]["groups"][0]["questions"][0]["number"] = 4
    doc["sections"][2]["groups"][0]["questions"][0]["number"] = 5
    doc["sections"][2]["groups"][0]["questions"][1]["number"] = 6
    # Break score sum: declared 100 vs actual 30, and subpart sum 3+6=9 != 10
    doc["meta"]["declared_total_score"] = 100
    doc["sections"][2]["groups"][0]["questions"][1]["subparts"][0]["points"] = 3
    # Inject forbidden topic "二次函数" and ASCII "sin" in Q3
    doc["sections"][1]["groups"][0]["questions"][0]["stem"] = "已知二次函数与 sin 30° 计算，求值。"

    res = verify_deterministic_gates(doc)
    assert res["passed"] is False
    codes = {i["code"]: i["severity"] for i in res["issues"]}
    assert codes["non_continuous_numbering"] == "P0"
    assert codes["score_sum_mismatch"] == "P0"
    assert codes["subpart_score_mismatch"] == "P1"
    assert codes["forbidden_topic_hit"] == "P0"


def test_layer2_ascii_forbidden_word_boundary_avoids_false_positive():
    doc = _sample_clean_math_paper()
    # Word "using" contains substring "sin" but must NOT falsely trigger "sin" forbidden hit
    doc["sections"][1]["groups"][0]["questions"][0]["explanation"] = "Solved by using basic algebra."
    res = verify_deterministic_gates(doc)
    assert res["passed"] is True
    assert not any(i["code"] == "forbidden_topic_hit" for i in res["issues"])


def test_layer1_strip_answers_leaks_zero_answer_or_rubric_content():
    doc = _sample_clean_math_paper()
    stripped_pack = strip_answers_for_blind_solve(doc)
    # Original must remain untouched
    assert doc["sections"][0]["groups"][0]["questions"][0]["answers"] == ["B"]
    assert "SAS" in doc["sections"][2]["groups"][0]["questions"][0]["explanation"]

    # Stripped copy and prompt must contain ZERO answers/explanations/rubrics
    serialized = json.dumps(stripped_pack["paper_without_answers"], ensure_ascii=False)
    for leaked in ("5+5+6=16", "SAS 判定定理", "列出对应相等三条件", "采用控制变量法", "压力越大滑动摩擦力越大"):
        assert leaked not in serialized
        assert leaked not in stripped_pack["blind_solve_prompt"]
    for sec in stripped_pack["paper_without_answers"]["sections"]:
        for grp in sec["groups"]:
            for q in grp["questions"]:
                assert q["answers"] == []
                assert q["explanation"] == ""
                assert q["rubric"] == []
    assert len(stripped_pack["questions"]) == 5


def test_layer1_compare_blind_solve_classifies_all_four_statuses():
    doc = _sample_clean_math_paper()
    blind_results = [
        {"question_no": 1, "answer": "B. 16", "status": "SOLVED"},
        {"question_no": 2, "answer": "A", "status": "SOLVED"},  # Gold is C -> MISMATCH
        {"question_no": 3, "answer": "x = 0.5", "status": "SOLVED"},  # Equivalent to 1/2 -> MATCH
        {"question_no": 4, "answer": "条件不足，缺图无法证明", "status": "UNSOLVABLE"},  # UNSOLVABLE
        {"question_no": 5, "answer": "控制接触面不变，测不同压力下的拉力", "status": "NEEDS_HUMAN"},  # NEEDS_HUMAN
    ]
    cmp_res = compare_blind_solve_results(doc, blind_results)
    assert cmp_res["total"] == 5
    assert cmp_res["counts"] == {
        "MATCH": 2,
        "MISMATCH": 1,
        "UNSOLVABLE": 1,
        "NEEDS_HUMAN": 1,
    }
    by_no = {it["question_no"]: it["status"] for it in cmp_res["items"]}
    assert by_no == {
        1: "MATCH",
        2: "MISMATCH",
        3: "MATCH",
        4: "UNSOLVABLE",
        5: "NEEDS_HUMAN",
    }


def test_layer3_human_spot_check_identifies_finale_geometry_experiment_and_blind_issues():
    doc = _sample_clean_math_paper()
    blind_results = [
        {"question_no": 1, "answer": "B", "status": "SOLVED"},
        {"question_no": 2, "answer": "A", "status": "SOLVED"},  # MISMATCH
        {"question_no": 3, "answer": "0.5", "status": "SOLVED"},
        {"question_no": 4, "answer": "条件不足", "status": "UNSOLVABLE"},  # UNSOLVABLE + geometry_proof + finale
        {"question_no": 5, "answer": "见解析", "status": "NEEDS_HUMAN"},  # diagram_experiment + finale
    ]
    full = verify_stem_paper(doc, blind_results=blind_results)
    spot = full["layer3_spot_check"]
    data = spot["json"]
    md = spot["markdown"]

    assert data["flagged_count"] >= 3
    flagged_by_no = {it["question_no"]: set(it["reasons"]) for it in data["items"]}
    assert "blind_mismatch" in flagged_by_no[2]
    assert {"blind_unsolvable", "geometry_proof", "finale_problem"} <= flagged_by_no[4]
    assert {"diagram_experiment", "finale_problem"} <= flagged_by_no[5]
    # Q1 and Q3 are clean low-risk matched items and should NOT clutter the 2-min checklist
    assert 1 not in flagged_by_no
    assert 3 not in flagged_by_no

    assert "# 人工" in md
    assert "盲解分歧" in md
    assert "几何证明题" in md
    assert "带图实验探究题" in md
    assert "压轴高分题" in md
