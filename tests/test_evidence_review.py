"""Cross-question checks on unseen inputs. No paid generation or stored papers."""
import copy

import pytest

from backend.exporters.preflight import plan_export
from backend.quality.checks import check_paper
from backend.text_parser import parse_paste_text


def draft(subject, stem, answer, explanation="说明。", rubric="说明依据得3分。"):
    raw = f"标题：课堂练习\n大题：综合 | 简答题 | 3\n1. {stem}\n答案：{answer}\n解析：{explanation}\n评分：{rubric}"
    return parse_paste_text(raw, subject_id=subject)["draft"]


def issues(doc, code):
    return [i for i in check_paper(doc)["issues"] if i["code"] == code]


def table_task():
    doc = draft("physics", "若要探究长度对读数的影响，应选择实验____与实验____。", "乙|丙",
                rubric="选乙得1分。；选丙得1分。；说明理由得1分。")
    group = doc["sections"][0]["groups"][0]
    rows = [["组别", "材料", "长度/cm", "读数", "温度/℃"],
            ["甲", "铁", "0", "9", "20"], ["乙", "铁", "2", "13", "20.0"],
            ["丙", "铁", "4", "14", "20"], ["丁", "铜", "4", "14", "20"]]
    group["media"] = [{"type": "table", "rows": rows}]
    return doc, group, group["questions"][0]


def test_control_pair_scope_is_advisory_and_uses_actual_rows():
    doc, group, q = table_task()
    original = copy.deepcopy(doc)
    found, = issues(doc, "control_pair_scope")
    assert "甲与乙、甲与丙、乙与丙" in found["message"] and "丁" not in found["message"]
    assert "零值" in found["message"] and found["entity_id"] == q["id"]
    assert not plan_export(doc)["unready_items"] and doc == original
    q["rubric"][-1] = "控制量任写一个得1分。"
    assert issues(doc, "control_pair_scope")
    q["rubric"] = ["同种材料且温度相同的任一有效组合得3分"]
    assert not issues(doc, "control_pair_scope")
    q["answers"] = ["乙", "丁"]
    assert "还改变了材料" in issues(doc, "control_pair_conflict")[0]["message"]
    q["answers"] = ["乙", "丙"]
    group["media"][0]["rows"][-2][-1] = "25"
    assert "温度" in issues(doc, "control_pair_conflict")[0]["message"]


def test_pipe_table_and_media_follow_same_rules():
    doc, group, q = table_task()
    rows = group.pop("media")[0]["rows"]
    group["media"] = []
    group["passage_body"] = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    assert len(issues(doc, "control_pair_scope")) == 1
    q["stem"] = "限定长度非零。" + q["stem"]
    assert not issues(doc, "control_pair_scope")


@pytest.mark.parametrize("kind", ["unknown", "duplicate", "extra_table", "other_outcome", "ragged"])
def test_ambiguous_or_incomplete_design_is_not_guessed(kind):
    doc, group, q = table_task()
    rows = group["media"][0]["rows"]
    if kind == "unknown":
        rows[1][-1] = "—"
    if kind == "duplicate":
        rows[2][0] = rows[1][0]
    if kind == "extra_table":
        q["media"] = copy.deepcopy(group["media"])
    if kind == "other_outcome":
        rows[0][1] = "另一次读数"
    if kind == "ragged":
        rows[-1].pop()
    assert not any(i["code"].startswith("control_pair") for i in check_paper(doc)["issues"])


def test_positions_need_evidence_not_just_the_word():
    doc = draft("science", "是否同意同学的观点？请结合数据说明。", "不同意。", rubric="答不同意得1分。；数据合理得2分。")
    assert issues(doc, "claim_evidence_scope")
    doc["sections"][0]["groups"][0]["questions"][0]["rubric"] = ["数据1分", "比较1分", "合理限定范围1分"]
    assert not issues(doc, "claim_evidence_scope")


@pytest.mark.parametrize("answer,flag", [
    ("第一阶段：1965年发生变化。", True), ("20世纪60年代出现转折。", True),
    ("1945年开始。", False), ("战后重建，1965年出现变化。", False),
    ("20世纪60年代回顾1945年的起点。", False),
])
def test_period_gap_is_a_query_not_a_date_completion(answer, flag):
    doc = draft("history", "概括1945年至1990年的阶段性变化。", answer)
    assert bool(issues(doc, "period_coverage")) == flag


def test_math_option_attribution_is_computed_not_matched_on_letter():
    doc = draft("math", "面积是多少？", "C", "A项漏乘 $\\frac{1}{3}$。")
    q = doc["sections"][0]["groups"][0]["questions"][0]
    q["options"] = [dict(key=k, text=str(v)) for k, v in zip("ABCD", (3, 18, 6, 12))]
    assert "对应B项" in issues(doc, "choice_reason_mismatch")[0]["message"]
    for explanation in ("B项漏乘1/3。", "D项漏除2。", "应注意单位。"):
        q["explanation"] = explanation
        assert not issues(doc, "choice_reason_mismatch")


def test_equation_rechecked_after_import_only_when_scope_is_clear():
    pytest.importorskip("sympy")
    doc = draft("math", "解方程 $x^2=49$。", "7")
    assert issues(doc, "equation_solution_set")
    q = doc["sections"][0]["groups"][0]["questions"][0]
    q["answers"] = ["±7"]
    assert not issues(doc, "equation_solution_set")
    q["answers"] = ["7"]
    q["stem"] = "求方程 $x^2=49$ 的正根。"
    assert not issues(doc, "equation_solution_set")


def teacher(doc, audience="teacher"):
    import io
    from docx import Document
    from backend.render_word import render_word_bytes
    from backend.to_material import to_material
    mat = to_material(doc, audience=audience)
    word = Document(io.BytesIO(render_word_bytes(mat, audience)))
    return "\n".join(p.text for p in word.paragraphs)


def test_explicit_matching_marks_follow_each_answer_and_quick_edition_stays_short():
    doc = draft("history", "分问作答。（1）概括。（1分）（2）简述。（2分）",
                "（1）甲答|（2）乙答", rubric="第（1）问1分：依据甲1分；第（2）问2分：依据乙2分")
    printed = teacher(doc)
    assert printed.index("甲答") < printed.index("依据甲") < printed.index("乙答") < printed.index("依据乙")
    assert printed.count("依据甲") == 1 and "依据甲" not in teacher(doc, "teacher_quick")
    assert "依据甲" not in teacher(doc, "student")
    parts = doc["sections"][0]["groups"][0]["questions"][0]["subparts"]
    parts[0]["points_value"], parts[1]["points_value"] = 2, 1
    printed = teacher(doc)
    assert printed.index("乙答") < printed.index("依据甲")
    parts[1]["points_value"] = 2  # Existing export guard hides conflicting step scores.
    assert "依据甲" not in teacher(doc)


def test_plain_criteria_do_not_invent_point_values_and_bands_keep_their_descriptors():
    plain = draft("chinese", "概括人物特点。", "真诚。", rubric="概括特点；结合原文")
    printed = teacher(plain)
    assert "概括特点" in printed and "结合原文" in printed
    assert "2 分" not in printed and "1 分" not in printed
    ranked = draft("chinese", "写一段文字。", "略。", rubric="一档（2—3分）：主题明确；叙述流畅；二档（0—1分）：偏题；表意不清")
    text = teacher(ranked)
    assert "主题明确；叙述流畅" in text and "偏题；表意不清" in text


def test_data_passage_carries_across_both_print_paths_without_teacher_leakage(tmp_path):
    import io
    from docx import Document
    from backend.render_word import render_word_bytes
    from backend.to_material import to_material
    from backend.word_edition import read_edition
    doc, group, q = table_task()
    group["passage_body"] = "本次实验均使用同一仪器。"
    next_q = copy.deepcopy(q)
    next_q.update(id="next", stem="选取两组，说明理由。", answers=["另一个答案。"])
    group["questions"].append(next_q)
    for audience in ("teacher", "student", "teacher_quick"):
        raw = render_word_bytes(to_material(doc, audience), audience)
        word = Document(io.BytesIO(raw))
        if audience == "teacher_quick":
            assert not word.tables
            continue
        assert len(word.tables) == 1
        assert all(c.paragraphs[0].paragraph_format.keep_with_next for c in word.tables[0].rows[-1].cells)
        ast = read_edition(raw, tmp_path).ast.sections[0].children
        linked, = [n for n in ast if n.type == "table"]
        assert linked.keep_next and linked.rows[-1][0].align == "center"
        text = "".join(p.text for p in word.paragraphs)
        assert "同一仪器" in text
        assert ("另一个答案" in text) == (audience == "teacher")
        if audience == "student":
            first = next(p for p in word.paragraphs if "探究长度" in p.text)
            assert first.paragraph_format.keep_with_next
    group["media"][0]["rows"] *= 3
    assert "同一仪器" not in teacher(doc)


def test_symbolic_response_does_not_inherit_calculation_working_space():
    from backend.print_rules import answer_area, print_profile
    q = dict(section_title="综合计算题", points_value=2, stem="写出反应的化学方程式。")
    profile = print_profile("chemistry")
    assert answer_area(q, "calculation", profile) == ("lines", 2)
    assert answer_area(dict(q, answer_area={"kind": "lines", "lines": 7}), "calculation", profile) == ("lines", 7)
    for stem in ("写出反应的化学方程式并计算产量。", "分别写出两种反应的化学方程式。", "计算生成物质量。"):
        mode, rows = answer_area(dict(q, stem=stem), "calculation", profile)
        assert mode == "working" and rows >= 4


def test_author_allocations_are_printed_only_once():
    doc = draft("chemistry", "说明依据。", "甲。", rubric="选对得1分。；阐明理由可得2分。")
    assert "1 分　选对\n2 分　阐明理由" in teacher(doc)


def test_explicit_grid_capacity_warning_never_changes_requested_cells():
    from backend.print_rules import answer_area, print_profile
    text = "标题：练笔\n大题：作文 | writing | 20\n1. 写一篇短文，240字左右。每行20格，共12行。\n答案：略。"
    doc = parse_paste_text(text, subject_id="chinese")["draft"]
    q = doc["sections"][0]["groups"][0]["questions"][0]
    assert "240格" in issues(doc, "essay_grid_capacity")[0]["message"]
    assert answer_area(q, "writing", print_profile("chinese")) == ("essay_grid", 12)
    assert not plan_export(doc)["unready_items"]
    for stem in ("240字以内，每行20格，共12行。", "约240字，每行20格，共15行。", "不少于240字。"):
        q["stem"] = stem
        assert not issues(doc, "essay_grid_capacity")


def test_long_answer_mentions_are_not_standalone_keys_but_copied_sentences_still_surface():
    shared = "老桥边的风"
    sentence = shared + "，把摊位上的纸风车吹得飞快，孩子们追着风车跑过小巷。"
    def paper(kind, answer):
        raw = (f"标题：阅读与表达\n大题：阅读 | reading | 3\n材料：\n{sentence}\n材料结束\n"
               f"1. 分析“{shared}”的作用。\n答案：引出故事。\n组结束\n"
               f"大题：表达 | {kind} | 4\n2. 描绘一个场面。\n答案：{answer}")
        return parse_paste_text(raw, subject_id="chinese")["draft"]
    essay = shared + "，让我想起很多年前的事情。我和姐姐只要背上书包，就比赛谁先跑过那段长长的石板路。雨天我们会慢下来。"
    assert not issues(paper("writing", essay), "cross_question_leak")
    assert not any("关键词" in w["message"] for w in issues(paper("short_answer", essay), "cross_question_leak"))
    assert issues(paper("writing", essay + sentence), "cross_question_leak")
    assert issues(paper("short_answer", shared), "cross_question_leak")
