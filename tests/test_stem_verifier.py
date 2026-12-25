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
    assert {"blind_needs_human", "diagram_experiment", "finale_problem"} <= flagged_by_no[5]
    # Q1 and Q3 are clean low-risk matched items and should NOT clutter the 2-min checklist
    assert 1 not in flagged_by_no
    assert 3 not in flagged_by_no

    assert "# 人工" in md
    assert "盲解分歧" in md
    assert "盲解待人工复核" in md
    assert "几何证明题" in md
    assert "带图实验探究题" in md
    assert "压轴高分题" in md


def test_layer3_needs_human_always_enters_spot_check_and_latex_geometry_triggers_proof():
    """Round 1 P1-1 & P1-2 regressions: NEEDS_HUMAN must never be silently dropped; LaTeX geometry symbols must trigger geometry_proof."""
    doc = {
        "meta": {"id": "r1_reg", "title": "八上数学几何回归卷", "subject_id": "math", "declared_total_score": 24},
        "sections": [
            {
                "id": "s_sol",
                "title": "解答题",
                "section_type": "solution",
                "score_each": 8,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q_geo1",
                                "number": 1,
                                "qtype": "solution",
                                "stem": r"已知点 $B, E, C, F$ 共线，$AB=DE$，$AC=DF$，$BE=CF$。(1) 求证：$\triangle ABC \cong \triangle DEF$；(2) 若 $\angle A=62^\circ$，求 $\angle F$。",
                                "options": [],
                                "answers": ["(1) 见解析；(2) 70°"],
                                "explanation": "SSS",
                                "points_value": 8,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q_geo2",
                                "number": 2,
                                "qtype": "solution",
                                "stem": r"过点 $B$ 作 $BE \perp AD$，过点 $C$ 作 $CF \perp AD$，且 $MN \parallel BC$，求证：$\triangle ACF \cong \triangle CBE$，并探究线段数量关系。",
                                "options": [],
                                "answers": ["(1) 见解析；(2) AF = CF + EF"],
                                "explanation": "AAS",
                                "points_value": 8,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q_non_geo",
                                "number": 3,
                                "qtype": "solution",
                                "stem": "某文具店购进甲、乙两种笔记本共 40 本，请说明最省钱方案并写出理由（注意不是证明题，也不含几何符号）。",
                                "options": [],
                                "answers": ["甲 20 本，乙 20 本，总利润 200 元，方案详见解析步骤说明。"],
                                "explanation": "一次函数最值",
                                "points_value": 8,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                        ],
                    }
                ],
            }
        ],
    }

    blind_results = [
        {"question_no": 1, "answer": "(1) 见解析；(2) 70°", "status": "SOLVED"},
        {
            "question_no": 2,
            "answer": "(1) 见解析；(2) AF^2 = CF^2 + EF^2",
            "status": "NEEDS_HUMAN",
            "reasoning": "主观/证明/长答案题存在表述差异，转入人工抽检。",
        },
        {
            "question_no": 3,
            "answer": "甲 20 本，乙 20 本，利润 200 元",
            "status": "NEEDS_HUMAN",
            "reasoning": "应用题表述差异，需人工复核。",
        },
    ]
    cmp_res = compare_blind_solve_results(doc, blind_results)
    assert cmp_res["counts"]["NEEDS_HUMAN"] == 2

    spot = generate_human_spot_check(doc, blind_report=cmp_res)
    by_no = {it["question_no"]: it for it in spot["json"]["items"]}

    # P1-2: Q1 and Q2 with LaTeX \triangle / \angle / \perp / \parallel / \cong + 求证 must be flagged geometry_proof
    assert "geometry_proof" in by_no[1]["reasons"]
    assert "geometry_proof" in by_no[2]["reasons"]
    # Non-geometry prose containing "证明" without geometry symbols must NOT trigger geometry_proof
    assert "geometry_proof" not in by_no[3]["reasons"]

    # P1-1: Both NEEDS_HUMAN questions (Q2 and Q3) MUST enter the Layer 3 spot-check list with clear labels & notes
    assert "blind_needs_human" in by_no[2]["reasons"]
    assert "盲解待人工复核" in by_no[2]["reason_labels"]
    assert any("AF^2 = CF^2 + EF^2" in n for n in by_no[2]["check_notes"])
    assert "blind_needs_human" in by_no[3]["reasons"]
    assert "盲解待人工复核" in spot["markdown"]

    # Also verify unparsed_blocks attached via after_id trigger geometry_proof while numeric range 0\sim 0.6 does not
    doc_with_ub = {
        "meta": {"id": "r1_ub", "title": "附带 unparsed_blocks 回归", "subject_id": "math"},
        "sections": [
            {
                "id": "s1",
                "title": "解答题",
                "section_type": "solution",
                "score_each": 8,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q_19",
                                "number": 1,
                                "qtype": "solution",
                                "stem": "已知点 B, E, C, F 共线，AB=DE，AC=DF，BE=CF。",
                                "options": [],
                                "answers": ["见解析"],
                                "explanation": "",
                                "points_value": 8,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q_range",
                                "number": 2,
                                "qtype": "solution",
                                "stem": r"选用量程 $0\sim 0.6\,\text{A}$ 的电流表，说明该实验可以证明结论。",
                                "options": [],
                                "answers": ["略"],
                                "explanation": "",
                                "points_value": 6,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                        ],
                    }
                ],
            }
        ],
        "unparsed_blocks": [
            {"after_id": "q_19", "raw": r"(1) 求证：$\triangle ABC \cong \triangle DEF$；"},
        ],
    }
    ub_spot = generate_human_spot_check(doc_with_ub)
    ub_by_no = {it["question_no"]: set(it["reasons"]) for it in ub_spot["json"]["items"]}
    assert "geometry_proof" in ub_by_no[1]
    assert "geometry_proof" not in ub_by_no.get(2, set())


def test_text_parser_stem_subparts_multiline_and_non_uniform_scores():
    """Fix A: subparts (1)/(2)/（1）/①, multiline experiment steps, and inline per-question scores."""
    from backend.text_parser import parse_paste_text

    raw = "\n".join(
        [
            "标题：八年级理科解析回归卷",
            "大题：实验探究题 | 简答题 | 10",
            "1. 某小组按以下两步探究浮力：",
            "步骤①：测重力 $5.4\\,\\text{N}$；",
            "步骤②：全部浸没示数 $3.4\\,\\text{N}$。",
            "请回答：",
            "(1) 求浮力大小。（4分）",
            "（2）写出结论。（6分）",
            "答案：(1) $2.0\\,\\text{N}$；(2) 排开液体体积越大浮力越大",
            "解析：按阿基米德原理计算。",
            "评分：(1) 4分；(2) 6分",
            "大题：解答题 | 解答题 | 9",
            "2. （本题6分）解方程 $2x - 4 = 0$。",
            "答案：$x = 2$",
            "3. （8分）已知点 $A, B$。",
            "① 求线段 $AB$ 的长；",
            "② 说明理由。",
            "答案：① $5$；② 见解析",
            "4. (10分) 利润应用题。",
            "答案：$200$",
            "5. 【12分】压轴综合题。",
            "(1) 求证：$\\triangle ABC \\cong \\triangle DEF$；",
            "(2) 求角度。",
            "答案：(1) 见解析；(2) $70^\\circ$",
            "试卷结束",
        ]
    )
    res = parse_paste_text(raw, subject_id="math")
    assert res["summary"]["unparsed_count"] == 0
    assert res["summary"]["question_count"] == 5
    assert res["summary"]["missing_answer_count"] == 0

    doc = res["draft"]
    qs = [q for s in doc["sections"] for g in s["groups"] for q in g["questions"]]
    assert "步骤①" in qs[0]["stem"] and "请回答：" in qs[0]["stem"]
    assert [sp["points_value"] for sp in qs[0]["subparts"]] == [4, 6]
    assert [q.get("points_value") for q in qs[1:]] == [6, 8, 10, 12]
    assert len(qs[2]["subparts"]) == 2
    assert len(qs[4]["subparts"]) == 2

    gate = verify_deterministic_gates(doc, declared_total_score=46)
    assert gate["passed"] is True
    assert gate["summary"]["computed_total_score"] == 46

    stripped = strip_answers_for_blind_solve(doc)
    assert len(stripped["questions"][0]["subparts"]) == 2
    assert len(stripped["questions"][4]["subparts"]) == 2
    assert "求浮力大小" in stripped["blind_solve_prompt"]
    assert "2.0" not in stripped["blind_solve_prompt"]
    assert "阿基米德" not in stripped["blind_solve_prompt"]


def test_layer2_negated_diagram_context_avoids_false_positive_while_real_ref_triggers_p0():
    """Fix B1: Q30 negated/non-diagram wording must not trigger P0; real 如图所示 still triggers P0."""
    doc = {
        "meta": {"id": "neg_fig", "title": "配图判定回归", "subject_id": "science", "declared_total_score": 18},
        "sections": [
            {
                "id": "s1",
                "title": "综合应用题",
                "section_type": "solution",
                "score_each": 6,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q_neg1",
                                "number": 1,
                                "qtype": "solution",
                                "stem": "如图思想（文字描述无须额外配图）：小科在校园操场跑完 800m 后呼吸急促。",
                                "options": [],
                                "answers": ["骨骼肌"],
                                "explanation": "",
                                "points_value": 6,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q_neg2",
                                "number": 2,
                                "qtype": "solution",
                                "stem": "如图描述（不需要配图，纯文字作答即可）：已知电源电压为 12V。",
                                "options": [],
                                "answers": ["0.2A"],
                                "explanation": "",
                                "points_value": 6,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q_real",
                                "number": 3,
                                "qtype": "solution",
                                "stem": "如图所示，点 D 在 BC 上，求证三角形全等。",
                                "options": [],
                                "answers": ["见解析"],
                                "explanation": "",
                                "points_value": 6,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    gate = verify_deterministic_gates(doc)
    assert gate["passed"] is False
    missing_qnos = [i["question_no"] for i in gate["issues"] if i["code"] == "missing_diagram"]
    assert missing_qnos == [3]


def test_math_q23_sympy_script_passthrough_cannot_be_overridden_by_llm_free_text():
    """Fix B2 & B4: Math Q23 coordinate verification via SymPy hard-blocks false gold answer and enters Layer 3 P0."""
    import sympy as sp
    from backend.text_parser import parse_paste_text

    # Independent SymPy coordinate calculation for Q23:
    # C(0,0), A(0,4), B(4,0), D(3,0) on BC; AD line: 4x + 3y - 12 = 0
    C = sp.Point(0, 0)
    A = sp.Point(0, 4)
    B = sp.Point(4, 0)
    D = sp.Point(3, 0)
    line_AD = sp.Line(A, D)
    F = line_AD.projection(C)
    E = line_AD.projection(B)

    AF = A.distance(F)
    CF = C.distance(F)
    EF = E.distance(F)
    BE = B.distance(E)
    AD = A.distance(D)

    assert AD == sp.Integer(5)
    assert AF == sp.Rational(16, 5)
    assert CF == sp.Rational(12, 5)
    assert EF == sp.Rational(12, 5)
    assert BE == sp.Rational(4, 5)
    # Refute (1) △ACF ≅ △CBE, (3) gold AF = CF + EF, and (3) wrong explanation AF^2 = CF^2 + EF^2
    congruent_check = (BE == CF)
    gold_rel_check = (AF == CF + EF)
    wrong_pythag_check = (AF**2 == CF**2 + EF**2)
    actual_rel_check = (EF == CF)
    assert congruent_check is False
    assert gold_rel_check is False
    assert wrong_pythag_check is False
    assert actual_rel_check is True

    raw_q23 = "\n".join(
        [
            "标题：数学Q23回归卷",
            "大题：解答题 | 解答题 | 12",
            r"23. （本题12分）在 $\triangle ABC$ 中，$\angle ACB = 90^\circ$，$AC = BC = 4$，点 $D$ 为 $BC$ 边上一点（不与 $B, C$ 重合），连接 $AD$，过点 $B$ 作 $BE \perp AD$ 交 $AD$ 的延长线于点 $E$，过点 $C$ 作 $CF \perp AD$ 于点 $F$。",
            r"(1) 求证：$\triangle ACF \cong \triangle CBE$；",
            r"(2) 当 $CD = 3$ 时，求 $AD$ 的长及 $CF$ 的长；",
            r"(3) 在点 $D$ 运动过程中，试探究线段 $AF, CF, EF$ 之间的数量关系，并说明理由。",
            r"答案：(1) 见解析（AAS证明全等）；(2) $AD = 5$，$CF = \frac{12}{5}$；(3) $AF = CF + EF$（即 $AF - EF = CF$）",
            "解析：原卷解析自相矛盾。",
            "试卷结束",
        ]
    )
    doc = parse_paste_text(raw_q23, subject_id="math")["draft"]
    doc["sections"][0]["groups"][0]["questions"][0]["number"] = 23
    script_stdout = json.dumps(
        {
            "question_no": 23,
            "computed_answer": f"(1) 不成立（反例CD=3时BE={BE}!=CF={CF}）；(2) AD={AD}, CF={CF}；(3) EF=CF（AF={AF}, CF={CF}, EF={EF}）",
            "assertions_passed": False,
            "counterexample_found": True,
            "evidence": f"SymPy坐标法实算: AF={AF}, CF={CF}, EF={EF}, BE={BE}; EF=CF成立, AF!=CF+EF, AF^2!=CF^2+EF^2",
        },
        ensure_ascii=False,
    )

    # Even if LLM free text tries to whitewash with status="SOLVED" and echoing gold answer,
    # stem_verifier MUST obey script_output and force MISMATCH/UNSOLVABLE + Layer 3 P0!
    blind_attempt = [
        {
            "question_no": 23,
            "answer": r"(1) 见解析（AAS证明全等）；(2) $AD = 5$，$CF = \frac{12}{5}$；(3) $AF = CF + EF$",
            "status": "SOLVED",
            "reasoning": "自由文本误以为原答案正确。",
            "script_output": script_stdout,
        }
    ]
    full = verify_stem_paper(doc, blind_results=blind_attempt, declared_total_score=12)
    cmp_item = full["layer1_blind_solve"]["comparison"]["items"][0]
    assert cmp_item["status"] in ("MISMATCH", "UNSOLVABLE")
    assert cmp_item["script_override"] is True
    assert "16/5" in cmp_item["reason"]

    spot_items = full["layer3_spot_check"]["json"]["items"]
    assert len(spot_items) == 1
    assert spot_items[0]["priority"] == "P0"
    assert any(r in ("blind_mismatch", "blind_unsolvable") for r in spot_items[0]["reasons"])
    assert "16/5" in full["layer3_spot_check"]["markdown"]

    # Also test standalone script_results contradiction (without assertions_passed flag) cannot be softened to NEEDS_HUMAN
    script_only_contradiction = json.dumps(
        [
            {
                "question_no": 23,
                "computed_answer": "(1) 不成立；(2) AD=5, CF=12/5；(3) EF=CF",
                "evidence": "AF=16/5, CF=EF=12/5",
            }
        ],
        ensure_ascii=False,
    )
    cmp2 = compare_blind_solve_results(
        doc,
        [{"question_no": 23, "answer": "MATCH", "status": "MATCH"}],
        script_results=script_only_contradiction,
    )
    assert cmp2["items"][0]["status"] == "MISMATCH"
    assert cmp2["items"][0]["script_override"] is True


def test_equivalent_expression_normalization_avoids_q21_false_mismatch_but_catches_real_error():
    """Fix B3: Equivalent LaTeX/algebraic expressions match (e.g. Q21), while genuine math errors still fail."""
    doc = {
        "meta": {"id": "eq_norm", "title": "等价表达式归一化测试", "subject_id": "math", "declared_total_score": 20},
        "sections": [
            {
                "id": "s1",
                "title": "解答题",
                "section_type": "solution",
                "score_each": 10,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q21",
                                "number": 21,
                                "qtype": "solution",
                                "stem": "某文具店购进甲、乙两种笔记本共 40 本。",
                                "options": [],
                                "answers": ["(1) $y = -2x + 240$；(2) 最多获利 $200$ 元，此时购进甲种 $20$ 本、乙种 $20$ 本"],
                                "explanation": "",
                                "points_value": 10,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q20",
                                "number": 20,
                                "qtype": "solution",
                                "stem": "求高 AD 与 BE 的长。",
                                "options": [],
                                "answers": [r"(1) $8$；(2) $\frac{48}{5}$"],
                                "explanation": "",
                                "points_value": 10,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    blind_ok = [
        {
            "question_no": 21,
            "answer": "(1) y = 240 - 2x；(2) 最多获利 200 元，此时购进甲种 20 本、乙种 20 本",
            "status": "SOLVED",
        },
        {
            "question_no": 20,
            "answer": "(1) AD = 8；(2) BE = 9.6",
            "status": "SOLVED",
        },
    ]
    res_ok = compare_blind_solve_results(doc, blind_ok)
    assert res_ok["counts"]["MATCH"] == 2

    blind_wrong = [
        {"question_no": 21, "answer": "(1) y = 2x + 240；(2) 最多获利 240 元，此时购进甲种 0 本、乙种 40 本", "status": "SOLVED"},
        {"question_no": 20, "answer": "(1) AD = 8；(2) BE = 10", "status": "SOLVED"},
    ]
    res_wrong = compare_blind_solve_results(doc, blind_wrong)
    assert res_wrong["counts"]["MATCH"] == 0
    assert res_wrong["items"][1]["status"] == "MISMATCH"


def test_attempt7_format_equivalence_positive_samples():
    """Attempt 7 P1-1 positive samples: scientific notation, single-sided units, parenthetical decimals,
    subscripts/prefixes, unordered coords, and Chinese quantity labels all MATCH deterministically."""
    doc = {
        "meta": {"id": "a7_pos", "title": "Attempt 7 格式等价正样本", "subject_id": "science", "declared_total_score": 40},
        "sections": [
            {
                "id": "s1",
                "title": "填空与解答",
                "section_type": "solution",
                "score_each": 5,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {"id": "q1", "number": 1, "qtype": "fill", "stem": "求 OP 最小值。", "options": [], "answers": [r"$\frac{24}{5}$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q2", "number": 2, "qtype": "solution", "stem": "平移并求面积。", "options": [], "answers": [r"(1) $A_1(2, -1)$，$B_1(5, 1)$，$C_1(6, -3)$；(2) $7$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q3", "number": 3, "qtype": "solution", "stem": "求 AD 与 BE。", "options": [], "answers": [r"(1) $8$；(2) $\frac{48}{5}$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q4", "number": 4, "qtype": "solution", "stem": "坐标系等腰动点。", "options": [], "answers": [r"(1) $A(8, 0)$，$B(0, 6)$，$AB = 10$；(2) $C(18, 0)$ 或 $C(\frac{7}{4}, 0)$；(3) 存在，$M(0, -4)$、$M(0, 16)$ 或 $M(0, -6)$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q5", "number": 5, "qtype": "fill", "stem": "潜水艇浮力。", "options": [], "answers": [r"$2 \times 10^7$ | 充水 | 不变"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q6", "number": 6, "qtype": "fill", "stem": "配制溶液。", "options": [], "answers": ["15 | 85 | 偏大"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q7", "number": 7, "qtype": "fill", "stem": "串并联电路。", "options": [], "answers": ["30 | 0.2 | 0.9"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q8", "number": 8, "qtype": "solution", "stem": "浮力与温控电路。", "options": [], "answers": [r"(1) $8\,\text{N}$；(2) $8 \times 10^{-4}\,\text{m}^3$；(3) 深度 $0.08\,\text{m}$（$8\,\text{cm}$），压强 $800\,\text{Pa}$，水温 $80^\circ\text{C}$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                        ],
                    }
                ],
            }
        ],
    }
    blind = [
        {"question_no": 1, "answer": "4.8", "status": "SOLVED", "script_output": {"computed_answer": "24/5 (4.8)", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 2, "answer": "(1) A1(2,-1), B1(5,1), C1(6,-3); (2) 7", "status": "SOLVED", "script_output": {"computed_answer": "(1) A1(2,-1), B1(5,1), C1(6,-3); (2) Area=7", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 3, "answer": "(1) 8; (2) 9.6", "status": "SOLVED", "script_output": {"computed_answer": "(1) AD = 8; (2) BE = 48/5 (9.6)", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 4, "answer": "(1) A(8,0), B(0,6), AB=10; (2) C(7/4,0) 或 (18,0); (3) 存在，(0,-6), (0,-4), (0,16)", "status": "SOLVED", "script_output": {"computed_answer": "(1) A(8,0), B(0,6), AB=10; (2) C: (7/4,0), (18,0); (3) M: (0,-6), (0,-4), (0,16)", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 5, "answer": "2×10⁷；充水；不变", "status": "SOLVED", "script_output": {"computed_answer": "2e7 N; 充水; 不变", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 6, "answer": "15；85；偏大", "status": "SOLVED", "script_output": {"computed_answer": "15 g; 85 mL; 偏大", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 7, "answer": "30；0.2；0.9", "status": "SOLVED", "script_output": {"computed_answer": "30 Ω; 0.2 A; 0.9 A", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 8, "answer": "(1) 8 N; (2) 8e-4 m^3; (3) 0.08 m, 800 Pa, 80°C", "status": "SOLVED", "script_output": {"computed_answer": "(1) 8 N; (2) 8e-4 m^3; (3) h = 0.08 m (8 cm), p = 800 Pa, T_stop=80°C", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
    ]
    res = compare_blind_solve_results(doc, blind)
    assert res["counts"] == {"MATCH": 8, "MISMATCH": 0, "UNSOLVABLE": 0, "NEEDS_HUMAN": 0}


def test_attempt7_anti_cheat_negative_samples_must_hard_block_p0():
    """Attempt 7 anti-cheat negative samples: genuine numeric/unit/assertion/forged-blind conflicts MUST hard-block as P0."""
    doc = {
        "meta": {"id": "a7_neg", "title": "Attempt 7 反作弊负样本", "subject_id": "science", "declared_total_score": 35},
        "sections": [
            {
                "id": "s1",
                "title": "综合",
                "section_type": "solution",
                "score_each": 5,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {"id": "q1", "number": 1, "qtype": "fill", "stem": "科学计数法错值。", "options": [], "answers": [r"$2 \times 10^8$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q2", "number": 2, "qtype": "fill", "stem": "分数错值。", "options": [], "answers": [r"$\frac{24}{7}$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q3", "number": 3, "qtype": "fill", "stem": "多空错值。", "options": [], "answers": ["15 | 80 | 偏大"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q4", "number": 4, "qtype": "solution", "stem": "利润最值伪造盲解文本。", "options": [], "answers": ["(1) $y = -2x + 240$；(2) 最多获利 $200$ 元，此时购进甲种 $20$ 本、乙种 $20$ 本"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q5", "number": 5, "qtype": "fill", "stem": "定性题但 assertions_passed=False。", "options": [], "answers": ["吸附悬浮杂质"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q6", "number": 6, "qtype": "choice", "stem": "定性选择题答案错选。", "options": [{"key": "A", "text": "1"}, {"key": "B", "text": "2"}, {"key": "C", "text": "3"}, {"key": "D", "text": "4"}], "answers": ["C"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q7", "number": 7, "qtype": "fill", "stem": "量纲冲突。", "options": [], "answers": [r"$20\,\text{kg}$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                        ],
                    }
                ],
            }
        ],
    }
    blind = [
        {"question_no": 1, "answer": "2×10^8", "status": "SOLVED", "script_output": {"computed_answer": "2e7 N", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 2, "answer": "24/7", "status": "SOLVED", "script_output": {"computed_answer": "24/5 (4.8)", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 3, "answer": "15 | 80 | 偏大", "status": "SOLVED", "script_output": {"computed_answer": "15 g; 85 mL; 偏大", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 4, "answer": "(1) y = -2x + 240；(2) 最多获利 200 元，此时购进甲种 20 本、乙种 20 本", "status": "SOLVED", "script_output": {"computed_answer": "(1) y = -2x + 240; (2) max profit=240 yuan", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 5, "answer": "吸附悬浮杂质", "status": "SOLVED", "script_output": {"computed_answer": "吸附沉降", "assertions_passed": False, "counterexample_found": False, "script_status": "QUALITATIVE"}},
        {"question_no": 6, "answer": "C", "status": "SOLVED", "script_output": {"computed_answer": "B", "assertions_passed": None, "counterexample_found": False, "script_status": "QUALITATIVE"}},
        {"question_no": 7, "answer": "20 kg", "status": "SOLVED", "script_output": {"computed_answer": "20 m", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
    ]
    full = verify_stem_paper(doc, blind_results=blind, declared_total_score=35)
    cmp_res = full["layer1_blind_solve"]["comparison"]
    assert cmp_res["counts"]["MISMATCH"] == 7
    assert cmp_res["counts"]["MATCH"] == 0
    assert cmp_res["counts"]["NEEDS_HUMAN"] == 0
    assert all(it["script_override"] is True for it in cmp_res["items"])

    spot = full["layer3_spot_check"]["json"]
    assert spot["p0_count"] == 7
    assert spot["p1_count"] == 0
    assert all(it["priority"] == "P0" for it in spot["items"])


def test_attempt7_qualitative_routing_preserves_matches_and_separates_p0_p1_layer3():
    """Attempt 7 P1-1 & P2-2: matched QUALITATIVE stays MATCH; unmatched QUALITATIVE/NEEDS_HUMAN and
    VERIFIED qualitative/proof summaries route to NEEDS_HUMAN (P1) with clean non-contradiction wording."""
    doc = {
        "meta": {"id": "a7_qual", "title": "Attempt 7 定性路由与分组测试", "subject_id": "science", "declared_total_score": 25},
        "sections": [
            {
                "id": "s1",
                "title": "综合",
                "section_type": "solution",
                "score_each": 5,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {"id": "q1", "number": 1, "qtype": "choice", "stem": "定性选择已匹配。", "options": [{"key": "A", "text": "1"}, {"key": "B", "text": "2"}, {"key": "C", "text": "3"}, {"key": "D", "text": "4"}], "answers": ["C"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q2", "number": 2, "qtype": "fill", "stem": "定性填空表述差异。", "options": [], "answers": ["吸附悬浮杂质使其沉降 | 不溶性 | 色素和异味"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q3", "number": 3, "qtype": "solution", "stem": "开放安全措施。", "options": [], "answers": ["(1) 低气压；(2) 关紧门窗减少外出"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q4", "number": 4, "qtype": "solution", "stem": "实验探究浮力。", "options": [], "answers": [r"(1) $2.0\,\text{N}$；(2) 液体密度相同时排开液体体积越大浮力越大；(3) $1.2 \times 10^3\,\text{kg/m}^3$"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                            {"id": "q5", "number": 5, "qtype": "solution", "stem": "硬伤错题。", "options": [], "answers": ["10"], "explanation": "", "points_value": 5, "subparts": [], "rubric": [], "media": []},
                        ],
                    }
                ],
            }
        ],
    }
    blind = [
        {"question_no": 1, "answer": "C", "status": "SOLVED", "script_output": {"computed_answer": "C", "assertions_passed": None, "counterexample_found": False, "script_status": "QUALITATIVE"}},
        {"question_no": 2, "answer": "吸附沉降；不溶性；色素和异味", "status": "SOLVED", "script_output": {"computed_answer": "吸附沉降(凝聚悬浮杂质); 不溶性; 色素和异味", "assertions_passed": None, "counterexample_found": False, "script_status": "QUALITATIVE"}},
        {"question_no": 3, "answer": "(1) 低气压; (2) 两条防台措施", "status": "SOLVED", "script_output": {"computed_answer": "(1) 低气压; (2) 两条合理防台措施", "assertions_passed": None, "counterexample_found": False, "script_status": "NEEDS_HUMAN"}},
        {"question_no": 4, "answer": "(1) 2.0 N; (2) 排开体积越大浮力越大; (3) 1.2e3 kg/m^3", "status": "SOLVED", "script_output": {"computed_answer": "(1) 2.0 N; (2) F_b increases with V_disp; (3) 1.2e3 kg/m^3", "assertions_passed": True, "counterexample_found": False, "script_status": "VERIFIED"}},
        {"question_no": 5, "answer": "10", "status": "UNSOLVABLE", "script_output": {"computed_answer": "FALSE", "assertions_passed": False, "counterexample_found": True, "script_status": "FAILED"}},
    ]
    full = verify_stem_paper(doc, blind_results=blind, declared_total_score=25)
    cmp_res = full["layer1_blind_solve"]["comparison"]
    by_no = {it["question_no"]: it for it in cmp_res["items"]}
    assert by_no[1]["status"] == "MATCH"
    assert by_no[2]["status"] == "NEEDS_HUMAN"
    assert by_no[3]["status"] == "NEEDS_HUMAN"
    assert by_no[4]["status"] == "NEEDS_HUMAN"
    assert by_no[5]["status"] == "UNSOLVABLE"
    for qn in (2, 3, 4):
        assert "矛盾" not in by_no[qn]["reason"]

    spot_json = full["layer3_spot_check"]["json"]
    spot_md = full["layer3_spot_check"]["markdown"]
    assert spot_json["p0_count"] == 1
    assert spot_json["p1_count"] == 3
    assert "## P0 硬矛盾 / 必改错题" in spot_md
    assert "## P1 定性 / 压轴 / 证明建议抽检" in spot_md
    p1_section = spot_md.split("## P1 定性 / 压轴 / 证明建议抽检", 1)[1]
    assert "矛盾" not in p1_section


def test_attempt7_non_uniform_question_points_e2e_unpack_to_verifier():
    """Attempt 7 P1-2 backend regression: structured.unpack -> text_parser -> stem_verifier preserves exact
    non-uniform question.points for both Math [6,6,8,8,10,10,12,12]=120 and Science [6,6,6,6,8,8]=160."""
    from backend.structured import unpack
    from backend.text_parser import parse_paste_text

    math_payload = {
        "target": {"count": 24, "points": 120, "minutes": 120},
        "title": "八年级上册数学期末模拟卷（满分120分）",
        "sections": [
            {
                "name": "选择题",
                "type": "choice",
                "points": 3,
                "instruction": "选出唯一正确选项。",
                "questions": [
                    {
                        "stem": f"数学选择第{i}题，求 {i}+1 的值。",
                        "options": [str(i), str(i + 1), str(i + 2), str(i + 3)],
                        "answer": "B",
                        "explanation": f"{i}+1={i+1}。",
                    }
                    for i in range(1, 11)
                ],
            },
            {
                "name": "填空题",
                "type": "fill",
                "points": 3,
                "instruction": "直接写出答案。",
                "questions": [
                    {"stem": f"数学填空第{i}题：{i}×2=____。", "answer": str(i * 2), "explanation": "直接计算。"}
                    for i in range(1, 7)
                ],
            },
            {
                "name": "解答题",
                "type": "solution",
                "points": 6,
                "instruction": "写出必要步骤。",
                "questions": [
                    {
                        "stem": f"数学解答第{idx}题，分值 {pts} 分。",
                        "points": pts,
                        "answer": str(pts),
                        "explanation": "按步求解。",
                        "rubric": [f"解答正确得 {pts} 分"],
                    }
                    for idx, pts in enumerate([6, 6, 8, 8, 10, 10, 12, 12], 1)
                ],
            },
        ],
    }
    math_unpacked = unpack(json.dumps(math_payload, ensure_ascii=False))
    assert not math_unpacked.get("needs_review")
    assert not any("目标为" in w for w in (math_unpacked.get("warnings") or []))
    assert "分值：12" in math_unpacked["text"]
    math_parsed = parse_paste_text(math_unpacked["text"], subject_id="math")
    assert math_parsed["summary"]["unparsed_count"] == 0
    math_doc = math_parsed["draft"]
    math_sol_pts = [
        q["points_value"]
        for g in math_doc["sections"][2]["groups"]
        for q in g["questions"]
    ]
    assert math_sol_pts == [6, 6, 8, 8, 10, 10, 12, 12]
    math_gate = verify_deterministic_gates(math_doc, declared_total_score=120)
    assert math_gate["passed"] is True
    assert math_gate["p0_count"] == 0
    assert math_gate["summary"]["computed_total_score"] == 120

    sci_payload = {
        "target": {"count": 32, "points": 160, "minutes": 120},
        "title": "八年级上册科学期末模拟卷（满分160分）",
        "sections": [
            {
                "name": "选择题",
                "type": "choice",
                "points": 3,
                "instruction": "每小题只有一个正确选项。",
                "questions": [
                    {
                        "stem": f"科学选择第{i}题。",
                        "options": ["甲", "乙", "丙", "丁"],
                        "answer": "A",
                        "explanation": "科学原理。",
                    }
                    for i in range(1, 16)
                ],
            },
            {
                "name": "填空题",
                "type": "fill",
                "points": 5,
                "instruction": "填写正确内容。",
                "questions": [
                    {"stem": f"科学填空第{i}题：____。", "answer": f"答案{i}", "explanation": "概念题。"}
                    for i in range(1, 8)
                ],
            },
            {
                "name": "实验探究题",
                "type": "short_answer",
                "points": 10,
                "instruction": "根据实验作答。",
                "questions": [
                    {
                        "stem": f"科学实验第{i}题。",
                        "answer": "控制变量法",
                        "explanation": "实验分析。",
                        "rubric": ["实验结论正确 10 分"],
                    }
                    for i in range(1, 5)
                ],
            },
            {
                "name": "综合应用题",
                "type": "solution",
                "points": 6,
                "instruction": "写出计算过程。",
                "questions": [
                    {
                        "stem": f"科学综合第{idx}题，分值 {pts} 分。",
                        "points": pts,
                        "answer": f"{pts} N",
                        "explanation": "按公式计算。",
                        "rubric": [f"公式与结果正确 {pts} 分"],
                    }
                    for idx, pts in enumerate([6, 6, 6, 6, 8, 8], 1)
                ],
            },
        ],
    }
    sci_unpacked = unpack(json.dumps(sci_payload, ensure_ascii=False))
    assert not sci_unpacked.get("needs_review")
    assert not any("目标为" in w for w in (sci_unpacked.get("warnings") or []))
    assert "分值：8" in sci_unpacked["text"]
    sci_parsed = parse_paste_text(sci_unpacked["text"], subject_id="science")
    assert sci_parsed["summary"]["unparsed_count"] == 0
    sci_doc = sci_parsed["draft"]
    sci_comp_pts = [
        q["points_value"]
        for g in sci_doc["sections"][3]["groups"]
        for q in g["questions"]
    ]
    assert sci_comp_pts == [6, 6, 6, 6, 8, 8]
    sci_gate = verify_deterministic_gates(sci_doc, declared_total_score=160)
    assert sci_gate["passed"] is True
    assert sci_gate["p0_count"] == 0
    assert sci_gate["summary"]["computed_total_score"] == 160


def test_attempt8_spot_check_markdown_is_teacher_readable_chinese_and_json_stays_auditable():
    """Attempt 8 P2: Teacher-facing Markdown spot-check uses clean Chinese summaries,
    hides raw English key=value dumps and collapses long evidence into <details>,
    while JSON retains full auditable script_verification."""
    doc = {
        "meta": {"id": "a8_spot_zh", "title": "Attempt 8 老师抽检单中文可读化测试", "subject_id": "math", "declared_total_score": 28},
        "sections": [
            {
                "id": "s1",
                "title": "解答题",
                "section_type": "solution",
                "score_each": 10,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q23",
                                "number": 23,
                                "qtype": "solution",
                                "stem": r"在 $\triangle ABC$ 中，$\angle ACB = 90^\circ$，$AC = BC = 4$，求证：$\triangle ACF \cong \triangle CBE$。",
                                "options": [],
                                "answers": [r"(1) 见解析（AAS证明全等）；(2) $AD = 5$，$CF = \frac{12}{5}$；(3) $AF = CF + EF$"],
                                "explanation": "",
                                "points_value": 12,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q22",
                                "number": 22,
                                "qtype": "solution",
                                "stem": "某商店销售商品，求最大利润。",
                                "options": [],
                                "answers": ["最大利润 200 元"],
                                "explanation": "",
                                "points_value": 10,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                            {
                                "id": "q16",
                                "number": 16,
                                "qtype": "fill",
                                "stem": "净水过程中加入明矾的作用是 ____。",
                                "options": [],
                                "answers": ["吸附悬浮杂质使其沉降"],
                                "explanation": "",
                                "points_value": 6,
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            },
                        ],
                    }
                ],
            }
        ],
    }

    long_eng_evidence = (
        "Subpart (1) CLAIM '△ACF ≅ △CBE' FAILS! Model C(0,0), A(0,4), B(4,0), D(t,0) (0<t<4). "
        "At t=3: AF=16/5=3.2000, CF=12/5=2.4000, BE=4/5=0.8000, CE=12*sqrt(2)/5=3.3941. "
        "Unordered sides differ at t=3 and t=2."
    )
    blind = [
        {
            "question_no": 23,
            "answer": "(1) 命题错误（反例 CD=3）；(2) AD=5, CF=12/5；(3) EF=CF",
            "status": "UNSOLVABLE",
            "script_output": {
                "computed_answer": "(1) FALSE: △ACF ≇ △CBE; (2) AD=5, CF=12/5; (3) EF = CF",
                "assertions_passed": False,
                "counterexample_found": True,
                "script_status": "FAILED",
                "evidence": long_eng_evidence,
            },
        },
        {
            "question_no": 22,
            "answer": "最大利润 200 元",
            "status": "SOLVED",
            "script_output": {
                "computed_answer": "max profit = 240 yuan",
                "assertions_passed": True,
                "counterexample_found": False,
                "script_status": "VERIFIED",
                "evidence": "SymPy check: max profit at x=0 is 240 yuan != 200 yuan.",
            },
        },
        {
            "question_no": 16,
            "answer": "吸附悬浮杂质并加速沉降",
            "status": "SOLVED",
            "script_output": {
                "computed_answer": "吸附沉降(凝聚悬浮杂质)",
                "assertions_passed": None,
                "counterexample_found": False,
                "script_status": "QUALITATIVE",
                "evidence": "Standard water purification stage: coagulation/sedimentation (alum).",
            },
        },
    ]

    full = verify_stem_paper(doc, blind_results=blind, declared_total_score=28)
    cmp_by_no = {it["question_no"]: it for it in full["layer1_blind_solve"]["comparison"]["items"]}
    assert cmp_by_no[23]["status"] == "UNSOLVABLE"
    assert cmp_by_no[23]["script_override"] is True
    assert cmp_by_no[23]["script_verification"]["assertions_passed"] is False
    assert cmp_by_no[23]["script_verification"]["counterexample_found"] is True
    assert cmp_by_no[23]["script_verification"]["script_status"] == "FAILED"
    assert cmp_by_no[22]["status"] == "MISMATCH"
    assert cmp_by_no[22]["script_override"] is True
    assert cmp_by_no[16]["status"] == "NEEDS_HUMAN"

    spot_json = full["layer3_spot_check"]["json"]
    spot_md = full["layer3_spot_check"]["markdown"]
    by_no = {it["question_no"]: it for it in spot_json["items"]}

    # JSON retains full auditable script_verification + technical_notes
    assert by_no[23]["priority"] == "P0"
    assert by_no[23]["script_verification"]["evidence"] == long_eng_evidence
    assert by_no[23]["technical_notes"] == [long_eng_evidence]
    assert by_no[22]["priority"] == "P0"
    assert by_no[16]["priority"] == "P1"

    # Markdown primary check_notes must NEVER dump raw English key=value flags or long English proof
    primary_note_lines = [line for line in spot_md.splitlines() if "核查要点：" in line]
    primary_joined = "\n".join(primary_note_lines)
    for forbidden in (
        "assertions_passed=False",
        "counterexample_found=True",
        "script_status=FAILED",
        "script_status=QUALITATIVE",
        "Model C(0,0)",
        "Standard water purification stage",
    ):
        assert forbidden not in primary_joined
        if "=" in forbidden and "script_" in forbidden or "assertions_" in forbidden or "counterexample_" in forbidden:
            assert forbidden not in spot_md

    # Chinese interception reason + conclusion contrast must be clearly visible
    assert "拦截原因：代码实算校验未通过、发现反例" in primary_joined
    assert "拦截原因：实算结论与参考答案矛盾" in primary_joined
    assert "脚本实算结论「" in primary_joined
    assert "参考答案「" in primary_joined
    assert "定性/开放题建议人工抽检" in primary_joined

    # Long raw English evidence is folded inside collapsible <details>
    assert "<details><summary>技术附注（原始脚本验证证据）</summary>" in spot_md
    assert "Model C(0,0)" in spot_md


def test_strip_answers_for_blind_solve_clears_raw_source_and_unparsed_blocks():
    """Security regression: stripped paper_without_answers must contain ZERO non-empty
    answers/explanation/rubric/raw_source and empty unparsed_blocks."""
    doc = _sample_clean_math_paper()
    doc["sources"] = [
        {
            "id": "src_1",
            "entry": "paste",
            "raw_source": "1. 题干\n答案：SECRET_RAW_ANSWER_B\n解析：SECRET_RAW_EXPLANATION_5+5+6=16\n评分：SECRET_RAW_RUBRIC",
        },
        {
            "id": "src_2",
            "entry": "ai",
            "raw_source": "答案：ANOTHER_SECRET_ANSWER",
        },
    ]
    doc["unparsed_blocks"] = [
        {"after_id": "q1", "raw": "解析：SECRET_UNPARSED_EXPLANATION"},
    ]

    stripped_pack = strip_answers_for_blind_solve(doc)
    stripped_doc = stripped_pack["paper_without_answers"]

    # Original doc remains untouched
    assert "SECRET_RAW_ANSWER_B" in doc["sources"][0]["raw_source"]
    assert len(doc["unparsed_blocks"]) == 1

    # Explicit structural assertions
    assert stripped_doc["unparsed_blocks"] == []
    assert len(stripped_doc["sources"]) == 2
    for src in stripped_doc["sources"]:
        assert src["raw_source"] == ""

    # Recursive walk: NO non-empty answers / explanation / rubric / raw_source anywhere in stripped JSON
    def _assert_no_leaked_fields(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("answers", "explanation", "rubric", "raw_source"):
                    assert not v, f"Leaked non-empty field {k!r}: {v!r}"
                _assert_no_leaked_fields(v)
        elif isinstance(node, list):
            for item in node:
                _assert_no_leaked_fields(item)

    _assert_no_leaked_fields(stripped_doc)

    serialized = json.dumps(stripped_doc, ensure_ascii=False)
    for secret in (
        "SECRET_RAW_ANSWER_B",
        "SECRET_RAW_EXPLANATION_5+5+6=16",
        "SECRET_RAW_RUBRIC",
        "ANOTHER_SECRET_ANSWER",
        "SECRET_UNPARSED_EXPLANATION",
        "5+5+6=16",
        "SAS 判定定理",
        "列出对应相等三条件",
    ):
        assert secret not in serialized
        assert secret not in stripped_pack["blind_solve_prompt"]





