"""Unit tests for Stage 1 deterministic engineering fixes."""
from __future__ import annotations

from pathlib import Path
import re

from backend.domain.slots import resolve
from backend.exporters.word.passages import _passage
from backend.exporters.word.teacher import _teacher
from backend.parsing.parser import parse_paste_text
from backend.quality.checks import check_paper
from backend.quality.media import _has_bound_table
from backend.to_material import _parse_explicit_rubric_points
from decimal import Decimal
from docx import Document


SAMPLE_2B_REPLY = """大题：书面表达 | 书面表达 | 20
说明：作答要求
61. 假设你是李华，学校英语报正在征集“社区周末行动”短文。请以“A Weekend in My Community”为题，写一篇英语短文，介绍你的周末社区安排。内容包括：1. 周六上午你打算在社区做什么；2. 周日下午你打算和谁去哪里做什么；3. 你这样安排的原因或感受。要求：使用be going to表达计划；词数60—80词；文中不得出现真实姓名和校名；书写规范。
答案：评分要点（合计20分）
1. 内容要点（5分）：完整写出周六上午的社区活动、周日下午的安排，以及安排原因或感受。
2. 语法表达（5分）：正确使用be going to表达计划，句子基本正确、意思清楚。
3. 篇章结构（4分）：有标题，按时间顺序组织内容，语句连贯。
4. 词数控制（3分）：全文60—80词。
5. 姓名校名规范（2分）：文中不出现真实姓名和校名。
6. 书写规范（1分）：拼写、大小写和标点基本规范。

参考范文：
A Weekend in My Community
This weekend, I am going to do some things in my community. On Saturday morning, I am going to clean the small park with my classmates. We can pick up rubbish and put it into the bins. On Sunday afternoon, I am going to go to the community library with my sister. We are going to read books and help put books in order. I feel happy because I can make our community clean and nice.
解析：范文正文共76词，不含标题，符合60—80词要求。范文依次写出周六上午和同学打扫小公园、周日下午和姐姐去社区图书馆看书并整理图书，以及“让社区干净美好”的感受，内容要点齐全。文中多次正确使用“am/is/are going to”表达周末计划，句子简单清楚，按时间顺序展开，未出现真实姓名和校名，书写规范。评分时按六条评分要点分别给分，分值相加为20分，不另设嵌套扣分拆行。
组结束"""


def test_2b_writing_repair_preserves_rubric_essay_and_explanation():
    res = parse_paste_text(SAMPLE_2B_REPLY, subject_id="english")
    draft = res["draft"]
    assert [b["raw"].strip() for b in draft["unparsed_blocks"] if b["raw"].strip() != "组结束"] == []
    qs = [q for s in draft["sections"] for g in s["groups"] for q in g["questions"]]
    assert len(qs) == 1
    q = qs[0]
    assert q["qtype"] == "writing"
    assert len(q["rubric"]) == 6
    pts = _parse_explicit_rubric_points(q["rubric"], Decimal("20"))
    assert pts == [Decimal("5"), Decimal("5"), Decimal("4"), Decimal("3"), Decimal("2"), Decimal("1")]
    assert len(q["answers"]) == 1
    essay = q["answers"][0]
    assert essay.startswith("A Weekend in My Community\nThis weekend")
    body = essay.split("\n", 1)[1]
    assert len(re.findall(r"[A-Za-z]+", body)) == 76
    assert q["explanation"].startswith("范文正文共76词")


def test_writing_empty_rubric_or_answer_warns():
    doc = {
        "schema_version": "1.0",
        "meta": {"title": "测试", "subject_id": "english", "print_profile": {"preset": "a4_1", "show_binding_line": False}},
        "sources": [{"id": "src_1", "entry": "paste", "raw_source": "x"}],
        "sections": [{
            "id": "sec_1",
            "title": "书面表达",
            "section_type": "writing",
            "score_each": 20,
            "student_direction": "",
            "groups": [{
                "id": "grp_1",
                "passage_body": "",
                "media": [],
                "questions": [{
                    "id": "q_1",
                    "qtype": "writing",
                    "stem": "Write a short passage.",
                    "options": [],
                    "answers": [],
                    "explanation": "",
                    "subparts": [],
                    "rubric": [],
                    "media": [],
                    "points_value": 20,
                }],
            }],
        }],
        "unparsed_blocks": [],
    }
    report = check_paper(doc)
    codes = {i["code"] for i in report["warnings"]}
    assert "rubric_missing" in codes
    assert "writing_answer_missing" in codes


def test_1b_single_question_multi_blank_no_conflict_or_shift():
    body = "A (1)____ B (2)____ C (3)____ D (4)____ E (5)____ F (6)____ G (7)____."
    qs = [{"id": "q_2", "stem": "完成第(1)—(7)空。", "answers": ["a", "b", "c", "d", "e", "f", "g"]}]
    slots = resolve(body, qs, first=2, kind="grammar")
    assert slots.errors == ()

    doc = Document()
    for name in ("TOSPassage", "TOSArticle", "TOSProse", "TOSPoem"):
        doc.styles.add_style(name, 1)
    profile = {"body_pt": 10.5, "line_pt": 15.0, "direction_pt": 9.5}
    _passage(doc, body, "语法填空（二）", "grammar", 0, first=2, profile=profile, q_count=1, show_label=False)
    text = "\n".join(p.text for p in doc.paragraphs)
    for k in range(1, 8):
        assert f"({k})" in text
    assert "(8)" not in text


def test_3b_q3_subpart_answer_mismatch_warns_and_avoids_misleading_numbers():
    doc_data = {
        "schema_version": "1.0",
        "meta": {"title": "物理", "subject_id": "physics", "print_profile": {"preset": "a4_1", "show_binding_line": False}},
        "sources": [{"id": "src_1", "entry": "paste", "raw_source": "x"}],
        "sections": [{
            "id": "sec_1",
            "title": "计算题",
            "section_type": "solution",
            "score_each": 12,
            "student_direction": "",
            "groups": [{
                "id": "grp_1",
                "passage_body": "",
                "media": [],
                "questions": [{
                    "id": "q_3",
                    "qtype": "solution",
                    "stem": "求下列各量：",
                    "options": [],
                    "answers": ["20N", "4N", "3m/s^2", "12m/s", "24m", "36m"],
                    "explanation": "解析",
                    "subparts": [{"id": f"p_{i}", "stem": f"问{i}", "answers": [], "media": []} for i in range(1, 6)],
                    "rubric": [],
                    "media": [],
                    "points_value": 12,
                }],
            }],
        }],
        "unparsed_blocks": [],
    }
    report = check_paper(doc_data)
    assert any(i["code"] == "subpart_answer_count_mismatch" for i in report["warnings"])

    wdoc = Document()
    for name in ("TOSAnswer", "TOSCriterion", "TOSAnalysis", "TOSStem"):
        wdoc.styles.add_style(name, 1)
    q = {
        "qtype": "solution",
        "answers": ["20N", "4N", "3m/s^2", "12m/s", "24m", "36m"],
        "explanation": "",
        "payload": {"subparts": [{"stem": f"问{i}"} for i in range(1, 6)]},
    }
    _teacher(wdoc, 3, q, 12, {"body_pt": 10.5, "line_pt": 15.0, "direction_pt": 9.5}, quick=False)
    lines = [p.text for p in wdoc.paragraphs]
    assert not any(ln.startswith("（6）") for ln in lines)
    assert any("共 5 小问" in ln for ln in lines)


def test_3a_varnothing_allowed():
    doc_data = {
        "schema_version": "1.0",
        "meta": {"title": "数学", "subject_id": "math", "print_profile": {"preset": "a4_1", "show_binding_line": False}},
        "sources": [{"id": "src_1", "entry": "paste", "raw_source": "x"}],
        "sections": [{
            "id": "sec_1",
            "title": "填空题",
            "section_type": "fill",
            "score_each": 5,
            "student_direction": "",
            "groups": [{
                "id": "grp_1",
                "passage_body": "",
                "media": [],
                "questions": [{
                    "id": "q_9",
                    "qtype": "fill",
                    "stem": "解集为空集用符号表示。",
                    "options": [],
                    "answers": [r"$\varnothing$"],
                    "explanation": r"答案是 $\varnothing$。",
                    "subparts": [],
                    "rubric": [],
                    "media": [],
                    "points_value": 5,
                }],
            }],
        }],
        "unparsed_blocks": [],
    }
    report = check_paper(doc_data)
    assert not any(i["code"] == "broken_math" for i in report["issues"])


def test_3b_embedded_pipe_table_without_separator_detected():
    q_with_table = {
        "stem": "具体组成如下表。\n|支路|串联组成|\n|1|L1与R1|\n|2|L2与R2|\n|3|L3与R3|",
        "media": [],
        "subparts": [],
    }
    q_without_table = {
        "stem": "具体组成如下表，请根据表格数据计算总电阻。",
        "media": [],
        "subparts": [],
    }
    assert _has_bound_table(q_with_table, {"media": [], "passage_body": ""}) is True
    assert _has_bound_table(q_without_table, {"media": [], "passage_body": ""}) is False
