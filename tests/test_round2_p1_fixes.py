"""Regression tests for Round 2 P1 fixes (Echo Round 1 blind audit)."""
import io
import json
import zipfile
from pathlib import Path

from backend.diagrams import check_diagram_completeness, inspect_diagram_image, render_diagram, sanitize_diagram_contract
from backend.draft_check import check_paper
from backend.render_pdf import render_locked_document
from backend.store import PaperStore
from backend.structured import SYSTEM, _clean_diagram_alt, detect_requested_count, unpack
from backend.subject_diagrams import _nice_axis_ticks, _nice_scale
from backend.text_parser import parse_paste_text, strip_rubric_prefix
from backend.to_material import to_material


# ---------------------------------------------------------------------------
# P1-01: duplicate_section covers synonymous/same basic non-passage types
# ---------------------------------------------------------------------------

def test_p1_01_duplicate_section_synonyms_and_true_false():
    raw = (
        "标题：九年级社会阶段练习\n"
        "大题：一、判断题 | 判断题 | 2\n"
        "1. 1689年英国通过《权利法案》。\n答案：正确\n解析：史实。\n"
        "大题：二、选择题 | 选择题 | 3\n"
        "2. 下列属于工业革命发明的是？\nA. 蒸汽机\nB. 指南针\n答案：A\n解析：史实。\n"
        "大题：三、填空题 | 填空题 | 2\n"
        "3. 文艺复兴的核心思想是____。\n答案：人文主义\n解析：史实。\n"
        "大题：四、判断正误 | 判断题 | 2\n"
        "4. 瓦特改良了蒸汽机。\n答案：正确\n解析：史实。\n"
        "大题：五、单选题 | 选择题 | 3\n"
        "5. 启蒙运动的中心在？\nA. 法国\nB. 英国\n答案：A\n解析：史实。\n"
        "大题：六、填空 | 填空题 | 2\n"
        "6. 新航路开辟后世界开始连为一个____。\n答案：整体\n解析：史实。\n"
        "大题：七、材料分析（一） | 简答题 | 6\n"
        "7. 简述启蒙运动的影响。\n答案：促进思想解放。\n解析：要点。\n"
        "大题：八、材料分析（二） | 简答题 | 6\n"
        "8. 简述工业革命的影响。\n答案：推动生产力发展。\n解析：要点。\n"
    )
    doc = parse_paste_text(raw, subject_id="zj_social")["draft"]
    report = check_paper(doc)
    assert report["errors"] == []
    dups = [w for w in report["warnings"] if w["code"] == "duplicate_section"]
    assert len(dups) == 3
    dup_msgs = " | ".join(d["message"] for d in dups)
    assert "判断正误" in dup_msgs
    assert "单选题" in dup_msgs
    assert "填空" in dup_msgs
    assert "材料分析" not in dup_msgs


# ---------------------------------------------------------------------------
# P1-02: geometry guidance, derived_points sanitize/render, alt length, warning
# ---------------------------------------------------------------------------

def test_p1_02_geometry_derived_points_alt_and_completeness():
    assert "derived_points" in SYSTEM
    assert "extra_segments" in SYSTEM
    assert "right_angles" in SYSTEM
    assert "待证结论严禁提前标出" in SYSTEM

    long_alt = "等腰三角形ABC中D为底边BC中点，DE垂直AB于E，DF垂直AC于F，用于证明DE等于DF的几何示意图"
    assert len(_clean_diagram_alt(long_alt)) == len(long_alt)
    assert len(_clean_diagram_alt("x" * 150)) == 100

    q6_stem = "在 △ABC 中，AB=AC，D 是 BC 中点，DE⊥AB 于 E，DF⊥AC 于 F，求证 DE=DF。"
    full_spec = {
        "kind": "triangle",
        "construct": {"type": "isosceles_triangle", "base": 6, "height": 5},
        "labels": ["A", "B", "C"],
        "derived_points": [
            {"name": "D", "kind": "midpoint", "of": "BC"},
            {"name": "E", "kind": "foot", "from": "D", "to": "AB"},
            {"name": "F", "kind": "foot", "from": "D", "to": "AC"},
        ],
        "extra_segments": ["DE", "DF"],
        "right_angles": ["DEB", "DFC"],
        "equal_segments": [["AB", "AC"], ["DE", "DF"]],
    }
    sanitized = sanitize_diagram_contract(full_spec, stem=q6_stem)
    # Pending proof DE=DF stripped, known AB=AC and DEB/DFC right angles preserved
    assert sanitized["equal_segments"] == [["AB", "AC"]]
    assert sanitized["right_angles"] == ["DEB", "DFC"]
    assert check_diagram_completeness(sanitized, q6_stem) == []

    png_bytes = render_diagram(sanitized, alt="等腰三角形辅助线", stem=q6_stem, sanitize=False)
    stats = inspect_diagram_image(png_bytes)
    assert stats["width"] == 1500 and stats["height"] == 900

    # Bare triangle ABC missing D, E, F triggers non-blocking completeness warning
    bare_spec = {
        "kind": "triangle",
        "points": [[0, 4], [-3, 0], [3, 0]],
        "labels": ["A", "B", "C"],
    }
    comp_warns = check_diagram_completeness(bare_spec, q6_stem)
    assert len(comp_warns) == 1
    assert "D" in comp_warns[0] and "E" in comp_warns[0] and "F" in comp_warns[0]

    payload = {
        "title": "几何测试",
        "target": {"count": 1, "points": 8},
        "sections": [
            {
                "name": "证明题",
                "type": "solution",
                "points": 8,
                "questions": [
                    {
                        "stem": q6_stem,
                        "answer": "证明略。",
                        "explanation": "利用全等三角形证明。",
                        "diagram": bare_spec,
                    }
                ],
            }
        ],
    }
    unpacked = unpack(json.dumps(payload, ensure_ascii=False))
    assert any("辅助点" in w and "D" in w for w in unpacked.get("warnings", []))


# ---------------------------------------------------------------------------
# P1-03: clean axis ticks, line chart top whitespace, force_diagram angle
# ---------------------------------------------------------------------------

def test_p1_03_clean_axis_ticks_line_whitespace_and_incline_angle():
    ticks_q5, step_q5 = _nice_axis_ticks(-3, 4, target_ticks=8)
    assert step_q5 in (1.0, 2.0, 5.0)
    assert all(float(t).is_integer() for t in ticks_q5)
    assert -2.3 not in ticks_q5 and -1.6 not in ticks_q5 and -0.9 not in ticks_q5

    ticks_dec, step_dec = _nice_axis_ticks(-2.3, 3.3, target_ticks=8)
    assert step_dec in (1.0, 2.0, 5.0)
    assert all(float(t).is_integer() for t in ticks_dec)

    _, _, bar_step = _nice_scale(10, ticks=4)
    assert bar_step in (1, 2, 5, 10)  # never 2.5

    fn_png = render_diagram({
        "kind": "function",
        "expression": "2*x - 1",
        "x_range": [-3, 4],
        "y_range": [-7, 7],
        "mark_intercepts": True,
        "title": "一次函数图像",
    })
    assert inspect_diagram_image(fn_png)["contrast"] > 100

    line_png = render_diagram({
        "kind": "line",
        "labels": ["2019", "2020", "2021", "2022", "2023"],
        "values": [20, 45, 60, 80, 100],
        "title": "某地增长趋势",
        "y_label": "指数",
        "unit": "%",
    })
    assert inspect_diagram_image(line_png)["contrast"] > 100

    # Compare incline force_diagram with explicit angle vs without angle key
    incline_with_angle = render_diagram({
        "kind": "force_diagram",
        "scene": "incline",
        "angle": 30,
        "forces": [{"label": "G", "angle": -90}, {"label": "N", "angle": 60}],
    })
    incline_no_angle = render_diagram({
        "kind": "force_diagram",
        "scene": "incline",
        "forces": [{"label": "G", "angle": -90}, {"label": "N", "angle": 60}],
    })
    assert inspect_diagram_image(incline_with_angle)["contrast"] > 100
    assert incline_with_angle != incline_no_angle


# ---------------------------------------------------------------------------
# P1-04: rubric prefix stripping & single-question writing score calibration
# ---------------------------------------------------------------------------

def test_p1_04_rubric_prefix_stripping_and_writing_calibration(tmp_path: Path):
    assert strip_rubric_prefix("评分：内容要点齐全（4分）") == "内容要点齐全（4分）"
    assert strip_rubric_prefix("评分：评分：语言表达准确（4分）") == "语言表达准确（4分）"
    assert strip_rubric_prefix("采分点：结构清晰") == "结构清晰"

    payload = {
        "title": "八年级英语随堂练",
        "target": {"count": 1, "points": 4},
        "sections": [
            {
                "name": "书面表达",
                "type": "writing",
                "points": 4,
                "instruction": "Write a short paragraph.",
                "questions": [
                    {
                        "stem": "Write about your favorite weekend activity.",
                        "answer": "I enjoy reading on weekends.",
                        "explanation": "覆盖内容要点并保持语法正确。",
                        "rubric": [
                            "评分：评分：内容要点齐全（4分）",
                            "评分标准：语言表达准确（4分）",
                        ],
                    }
                ],
            }
        ],
    }
    unpacked = unpack(json.dumps(payload, ensure_ascii=False))
    assert "大题：书面表达 | 书面表达 | 8" in unpacked["text"]
    assert "评分：评分：" not in unpacked["text"]
    assert "评分标准：" not in unpacked["text"]
    assert any("已自动校准为 8 分" in w for w in unpacked.get("warnings", []))

    # Respect explicit limits when calibrating would move further from target
    payload_bounded = json.loads(json.dumps(payload, ensure_ascii=False))
    payload_bounded["target"] = {"count": 1, "points": 4}
    unpacked_bounded = unpack(json.dumps(payload_bounded, ensure_ascii=False), limits={"points": 4})
    assert "大题：书面表达 | 书面表达 | 4" in unpacked_bounded["text"]

    # Parse a legacy text carrying repeated prefixes -> stripped at parse, material, and Word XML layers
    parsed = parse_paste_text(
        "标题：英语写作测试\n"
        "大题：书面表达 | 书面表达 | 8\n"
        "1. Write about your hobby.\n"
        "答案：I like drawing.\n"
        "解析：要点明确。\n"
        "评分：评分：内容要点齐全（4分）；评分要点：语言表达准确（4分）\n",
        subject_id="english",
    )["draft"]
    q_rubric = parsed["sections"][0]["groups"][0]["questions"][0]["rubric"]
    assert q_rubric == ["内容要点齐全（4分）", "语言表达准确（4分）"]

    # Even if a stored doc still carries a dirty prefix, to_material and render_word strip it
    parsed["sections"][0]["groups"][0]["questions"][0]["rubric"] = [
        "评分：内容要点齐全（4分）",
        "评分：评分：语言表达准确（4分）",
    ]
    mat = to_material(parsed, audience="teacher")
    steps = mat["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["rubric"]["methods"][0]["steps"]
    assert all(not s["criterion"].startswith("评分") for s in steps)

    stored = PaperStore(tmp_path / "store").create_paper(parsed)
    word_out = render_locked_document(stored, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
    with zipfile.ZipFile(io.BytesIO(word_out.content)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
    assert "评分：内容要点齐全" not in xml
    assert "评分：评分：" not in xml
    assert steps[0]["criterion"] == "内容要点齐全（4分）"
    # Word moves an unambiguous trailing mark to the score column exactly once.
    from docx import Document
    word = Document(io.BytesIO(word_out.content))
    assert [p.text for p in word.paragraphs if p.style.name == "TOSCriterion"] == [
        "4 分　内容要点齐全", "4 分　语言表达准确",
    ]


# ---------------------------------------------------------------------------
# P1-05: detect_requested_count compound breakdowns & explanation subtotals
# ---------------------------------------------------------------------------

def test_p1_05_compound_requested_count_and_subquestion_subtotals():
    assert detect_requested_count("含2道病句修改、1篇课外阅读3道简答题、1道写话") == 6
    assert detect_requested_count("含2道单选、2道填空、2道解答题") == 6
    assert detect_requested_count("包括3道判断、4道选择、2道材料分析") == 9
    assert detect_requested_count("1篇完形填空5空、1篇阅读理解4道选择、1道书面表达") == 10
    assert detect_requested_count("2道选择题、1道作图题、1道函数综合解答题") == 4
    assert detect_requested_count("含1篇阅读理解共3题、2道选择题") == 5
    # Incomplete breakdown (reading passage without question count) must return None rather than guessing 2
    assert detect_requested_count("含2道单选、1篇阅读理解") is None
    # Explicit total still wins
    assert detect_requested_count("共10题，含2道选择、3道填空、5道解答") == 10

    # 04 Math Q5: 20 pts with subquestion subtotals written in explanation (no false positive)
    doc_ok_expl = {
        "meta": {"title": "函数综合", "subject_id": "math"},
        "sections": [
            {
                "id": "sec_1",
                "title": "解答题",
                "section_type": "solution",
                "score_each": 20,
                "groups": [
                    {
                        "id": "grp_1",
                        "questions": [
                            {
                                "id": "q1",
                                "qtype": "solution",
                                "stem": "已知一次函数……（1）求解析式；（2）求面积。",
                                "options": [],
                                "answers": ["（1）y=2x-1；（2）S=4"],
                                "explanation": "（1）代入求得 k=2, b=-1，共 10 分；（2）求交点并计算面积，共 10 分。",
                                "rubric": [],
                                "subparts": [],
                                "media": [],
                            }
                        ],
                    }
                ],
            }
        ],
    }
    report_ok = check_paper(doc_ok_expl)
    assert not any(w["code"] == "rubric_score_mismatch" for w in report_ok["warnings"])

    # Split subtotals across explanation and rubric summing to 20 -> no false positive
    doc_ok_split = json.loads(json.dumps(doc_ok_expl, ensure_ascii=False))
    q_split = doc_ok_split["sections"][0]["groups"][0]["questions"][0]
    q_split["explanation"] = "（1）求解析式，共 10 分。"
    q_split["rubric"] = ["（2）求面积，共 10 分。"]
    report_split = check_paper(doc_ok_split)
    assert not any(w["code"] == "rubric_score_mismatch" for w in report_split["warnings"])

    # True contradiction (6 + 6 = 12 != 20) still warns
    doc_bad = json.loads(json.dumps(doc_ok_expl, ensure_ascii=False))
    doc_bad["sections"][0]["groups"][0]["questions"][0]["explanation"] = "（1）共 6 分；（2）共 6 分。"
    report_bad = check_paper(doc_bad)
    assert any(w["code"] == "rubric_score_mismatch" for w in report_bad["warnings"])


# ---------------------------------------------------------------------------
# R2-P1-02: duplicate_stem non-blocking warning in draft_check
# ---------------------------------------------------------------------------

def test_r2_p1_02_duplicate_stem_warning():
    raw = (
        "标题：温州社会补题检查\n"
        "大题：一、判断题 | 判断题 | 2\n"
        "1. 1689年英国通过《权利法案》。\n答案：正确\n解析：史实。\n"
        "2. 瓦特改良了蒸汽机。\n答案：正确\n解析：史实。\n"
        "3. 1689年，英国通过《权利法案》（ ）\n答案：正确\n解析：重复题干。\n"
    )
    doc = parse_paste_text(raw, subject_id="zj_social")["draft"]
    report = check_paper(doc)
    assert report["errors"] == []
    dups = [w for w in report["warnings"] if w["code"] == "duplicate_stem"]
    assert len(dups) == 1
    assert dups[0]["level"] == "warning"
    assert dups[0]["question_no"] == 3
    assert "第 1 题" in dups[0]["message"]

    # Inline blank-only stems like (1) must not trigger duplicate_stem
    doc_blanks = {
        "meta": {"title": "语法填空", "subject_id": "english"},
        "sections": [
            {
                "id": "sec_1",
                "title": "语法填空",
                "section_type": "grammar",
                "score_each": 1,
                "groups": [
                    {
                        "id": "grp_1",
                        "passage_body": "She (1)____ home.",
                        "questions": [
                            {"id": "q1", "qtype": "fill", "stem": "(1)", "options": [], "answers": ["goes"], "explanation": "", "rubric": [], "subparts": [], "media": []},
                        ],
                    },
                    {
                        "id": "grp_2",
                        "passage_body": "He (1)____ home.",
                        "questions": [
                            {"id": "q2", "qtype": "fill", "stem": "（1）", "options": [], "answers": ["runs"], "explanation": "", "rubric": [], "subparts": [], "media": []},
                        ],
                    },
                ],
            }
        ],
    }
    report_blanks = check_paper(doc_blanks)
    assert not any(w["code"] == "duplicate_stem" for w in report_blanks["warnings"])


# ---------------------------------------------------------------------------
# P2-01: parenthetical score with comma lead-in clause in draft_check
# ---------------------------------------------------------------------------

def test_p2_01_paren_score_with_comma_lead_in():
    doc = {
        "meta": {"title": "高中物理计算", "subject_id": "physics"},
        "sections": [
            {
                "id": "sec_1",
                "title": "计算题",
                "section_type": "calculation",
                "score_each": 6,
                "groups": [
                    {
                        "id": "grp_1",
                        "questions": [
                            {
                                "id": "q3",
                                "qtype": "calculation",
                                "stem": "求滑块在斜面上的加速度。",
                                "options": [],
                                "answers": ["a = 2 m/s^2"],
                                "explanation": "先画图（受力分析正确，2分），再列牛顿第二定律（列出公式，得2分），代入数据解得结果（结果正确，2分）。",
                                "rubric": [
                                    "受力图规范（受力分析正确，2分）",
                                    "方程正确（列出公式，得2分）",
                                    "计算准确（结果正确，2分）",
                                ],
                                "subparts": [],
                                "media": [],
                            }
                        ],
                    }
                ],
            }
        ],
    }
    report = check_paper(doc)
    assert not any(w["code"] == "rubric_score_mismatch" for w in report["warnings"])

    # Real mismatch (2 + 2 = 4 != 6) still warns
    doc_bad = json.loads(json.dumps(doc, ensure_ascii=False))
    q_bad = doc_bad["sections"][0]["groups"][0]["questions"][0]
    q_bad["explanation"] = "（受力分析正确，2分），（列出公式，得2分）。"
    q_bad["rubric"] = []
    report_bad = check_paper(doc_bad)
    assert any(w["code"] == "rubric_score_mismatch" for w in report_bad["warnings"])


# ---------------------------------------------------------------------------
# P3-01: Chinese essay grid top margin
# ---------------------------------------------------------------------------

def test_p3_01_essay_grid_top_margin():
    typ = Path("tutoros_typst/templates/components/answer_area.typ").read_text(encoding="utf-8")
    assert "v(8pt)\n    align(center, table(" in typ or "v(8pt)\r\n    align(center, table(" in typ
