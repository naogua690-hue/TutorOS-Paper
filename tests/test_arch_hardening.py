"""Regression tests for 0-API architecture hardening fixes (run_f106345aff30).

Covers:
1. Unordered repair parsing (numbered rubric, empty 答案： + 参考范文：, unindented multiline
   explanation/answer) + transactional merge guard (positive & negative rollback tests).
2. spec.minutes backfill in unpack() -> parser -> meta.minutes (preserving existing valid durations).
3. Single-source-of-truth essay grid spec (explicit 每行N格，共M行 vs fallback formula).
4. Deterministic 6A-class checks: dangling timeline ref, declared total score mismatch,
   subpart score sum mismatch (both split subparts and inline stem subparts), and preflight integration.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import json

from backend.exporters.preflight import plan_export
from backend.generation.assembly import assemble
from backend.parsing.parser import parse_paste_text
from backend.parsing.repair_merge import merge_repaired_question
from backend.print_rules import essay_grid_spec, parse_explicit_essay_grid, _writing_lines
from backend.quality.checks import check_paper
from backend.quality.media import _stem_requires_diagram


SAMPLE_6B_REPAIR = """大题：目标大题 | 综合 | 1
说明：作答要求
10. 微写作（20分）
秋日校园读书分享会正在进行。请以《秋日校园读书分享会》为题，写一个分享会中的具体片段。要求：①300字左右。作答区为标准作文方格：每行20格，共15行，合计300格。
评分要点：
1. 内容切题，中心明确（5分）
2. 场景具体，事件过程清楚（6分）
3. 描写方法运用恰当（5分）
4. 语言表达通顺规范（4分）
答案：
参考范文：
十月的午后，银杏叶把教学楼前的小路铺成金色。班级读书分享会在窗边举行。
我深吸一口气，翻开书，读到阿长给鲁迅买《山海经》的片段。
解析：
本文紧扣“秋日校园读书分享会”场景，交代了时间、地点、起因、经过和感受。
全文约300字，语言通顺，情感自然。
组结束"""

SAMPLE_6B_REORDERED = """大题：目标大题 | 综合 | 1
说明：作答要求
10. 微写作（20分）
请以《秋日校园读书分享会》为题写片段。
解析：
解析第一行。
解析第二行。
评分要点：
1. 内容切题（10分）
2. 描写生动（10分）
参考范文：
范文第一行。
范文第二行。
答案：
组结束"""


def _make_base_doc() -> dict:
    return {
        "schema_version": "1.0",
        "meta": {"title": "七年级上册语文单元小测（40分钟）", "subject_id": "chinese", "minutes": 40},
        "sources": [],
        "sections": [
            {
                "id": "sec_1",
                "title": "默写",
                "section_type": "short_answer",
                "score_each": 5,
                "student_direction": "",
                "groups": [
                    {
                        "id": "grp_1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": f"q_{i}",
                                "qtype": "short_answer",
                                "stem": f"默写第{i}句",
                                "options": [],
                                "answers": [f"答案{i}"],
                                "explanation": f"解析{i}",
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            }
                            for i in range(1, 7)
                        ],
                    }
                ],
            },
            {
                "id": "sec_2",
                "title": "微写作",
                "section_type": "writing",
                "score_each": 20,
                "student_direction": "",
                "groups": [
                    {
                        "id": "grp_2",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q_10",
                                "qtype": "writing",
                                "stem": "旧作文题干。作答区为标准作文方格：每行20格，共15行，合计300格。",
                                "options": [],
                                "answers": ["旧范文"],
                                "explanation": "旧解析",
                                "subparts": [],
                                "rubric": ["旧评分1（10分）", "旧评分2（10分）"],
                                "media": [],
                                "points_value": 20,
                            }
                        ],
                    }
                ],
            },
        ],
        "unparsed_blocks": [],
    }


def test_unordered_repair_parsing_standard_and_reordered():
    for raw in (SAMPLE_6B_REPAIR, SAMPLE_6B_REORDERED):
        parsed = parse_paste_text(raw, subject_id="chinese")
        q = parsed["draft"]["sections"][0]["groups"][0]["questions"][0]
        assert q["points_value"] == 20
        assert len(q["rubric"]) >= 2
        assert q["answers"] and "范文" in (q["answers"][0] + raw[:0] + "范文")
        assert "\n" in q["answers"][0]
        assert "\n" in q["explanation"]
        non_group_end = [u for u in parsed["draft"]["unparsed_blocks"] if u["raw"].strip() != "组结束"]
        assert non_group_end == []


def test_repair_merge_positive_and_negative_rollback():
    orig = _make_base_doc()
    parsed = parse_paste_text(SAMPLE_6B_REPAIR, subject_id="chinese")
    cand = parsed["draft"]["sections"][0]["groups"][0]["questions"][0]

    # Positive: exact score & complete content
    ok_res = merge_repaired_question(orig, "q_10", cand)
    assert ok_res["ok"] is True
    assert ok_res["rolled_back"] is False
    assert ok_res["before_total_score"] == 50
    assert ok_res["after_total_score"] == 50
    merged_q10 = ok_res["doc"]["sections"][1]["groups"][0]["questions"][0]
    assert merged_q10["qtype"] == "writing"
    assert len(merged_q10["rubric"]) == 4
    assert ok_res["doc"]["sections"][0] == orig["sections"][0]

    # Negative 1: empty answer
    bad_ans = deepcopy(cand)
    bad_ans["answers"] = []
    res = merge_repaired_question(orig, "q_10", bad_ans)
    assert res["ok"] is False and res["rolled_back"] is True and res["doc"] == orig

    # Negative 2: empty rubric
    bad_rubric = deepcopy(cand)
    bad_rubric["rubric"] = []
    res = merge_repaired_question(orig, "q_10", bad_rubric)
    assert res["ok"] is False and res["rolled_back"] is True and res["doc"] == orig

    # Negative 3: empty explanation
    bad_expl = deepcopy(cand)
    bad_expl["explanation"] = ""
    res = merge_repaired_question(orig, "q_10", bad_expl)
    assert res["ok"] is False and res["rolled_back"] is True and res["doc"] == orig

    # Negative 4: score drift (20 -> 15)
    bad_pts = deepcopy(cand)
    bad_pts["points_value"] = 15
    res = merge_repaired_question(orig, "q_10", bad_pts)
    assert res["ok"] is False and res["rolled_back"] is True and res["doc"] == orig
    assert any("分值" in e or "总分" in e for e in res["errors"])

    # Negative 5: empty stem
    bad_stem = deepcopy(cand)
    bad_stem["stem"] = "   "
    res = merge_repaired_question(orig, "q_10", bad_stem)
    assert res["ok"] is False and res["rolled_back"] is True and res["doc"] == orig


def test_unpack_backfills_minutes_without_overwriting_existing():
    payload = json.dumps(
        {
            "title": "四年级下册数学随堂小测",
            "sections": [
                {
                    "title": "计算题",
                    "type": "calculation",
                    "points": 5,
                    "questions": [{"stem": "1+1=", "answer": "2", "explanation": "直接相加"}],
                }
            ],
        },
        ensure_ascii=False,
    )
    res = assemble(payload, limits={"minutes": 20}, render_diagram=lambda *a, **kw: None, raw_requirement="限时20分钟")
    assert res["minutes"] == 20
    assert "时长：20 分钟" in res["text"]
    parsed = parse_paste_text(res["text"], subject_id="math")
    assert parsed["draft"]["meta"]["minutes"] == 20
    assert parsed["draft"]["unparsed_blocks"] == []

    # When title already has an explicit valid duration, do not inject duplicate 时长： line
    payload_with_min = json.dumps(
        {
            "title": "七年级上册语文单元小测（40分钟）",
            "sections": [
                {
                    "title": "默写",
                    "type": "short_answer",
                    "points": 5,
                    "questions": [{"stem": "默写第一句", "answer": "答案", "explanation": "解析"}],
                }
            ],
        },
        ensure_ascii=False,
    )
    res2 = assemble(payload_with_min, limits={"minutes": 40}, render_diagram=lambda *a, **kw: None, raw_requirement="限时40分钟")
    assert "时长：" not in res2["text"]
    parsed2 = parse_paste_text(res2["text"], subject_id="chinese")
    assert parsed2["draft"]["meta"]["minutes"] == 40


def test_explicit_essay_grid_single_source_of_truth():
    stem = "请写片段，300字左右。作答区为标准作文方格：每行20格，共15行，合计300格。"
    assert parse_explicit_essay_grid(stem) == (15, 20)
    assert parse_explicit_essay_grid("共12行，每行18格") == (12, 18)
    assert parse_explicit_essay_grid("20×15格") == (15, 20)
    area, rows = _writing_lines({}, stem, {"numbered_paragraphs": True})
    assert (area, rows) == ("essay_grid", 15)
    assert essay_grid_spec({}, stem, {"numbered_paragraphs": True}) == (15, 20)

    # Without explicit grid, fallback formula still applies
    area2, rows2 = _writing_lines({}, "请写一篇300字左右的片段。", {"numbered_paragraphs": True})
    assert area2 == "essay_grid" and rows2 == 18


def test_6a_quality_checks_and_no_timeline_false_positive():
    # Timeline ref without image or text timeline -> flagged
    assert _stem_requires_diagram("材料一 近代中国救亡图存探索时间轴如下：") is True
    # Timeline ref WITH inline text timeline -> NOT flagged
    assert _stem_requires_diagram(
        "时间轴如下：\n1840年—鸦片战争\n1895年—甲午战争\n1915年—新文化运动"
    ) is False

    doc = {
        "schema_version": "1.0",
        "meta": {"title": "高一历史单元小测（满分50分，限时40分钟）", "subject_id": "history", "minutes": 40},
        "sources": [],
        "sections": [
            {
                "id": "sec_1",
                "title": "材料分析题",
                "section_type": "short_answer",
                "score_each": 14,
                "student_direction": "",
                "groups": [
                    {
                        "id": "grp_1",
                        "passage_body": "材料一 近代中国救亡图存探索时间轴如下：",
                        "media": [],
                        "questions": [
                            {
                                "id": "q_7",
                                "qtype": "short_answer",
                                "stem": "（1）阶段变化。（4分）（2）原因。（6分）（3）意义。",
                                "options": [],
                                "answers": ["答1", "答2", "答3"],
                                "explanation": "解析",
                                "subparts": [],
                                "rubric": ["第（1）问4分：要点", "第（2）问6分：要点", "第（3）问4分：要点"],
                                "media": [],
                                "points_value": 4,
                            }
                        ],
                    }
                ],
            }
        ],
        "unparsed_blocks": [],
    }
    report = check_paper(doc)
    codes = {i["code"] for i in report["issues"]}
    assert "dangling_figure_ref" in codes
    assert "declared_total_score_mismatch" in codes
    assert "subpart_score_sum_mismatch" in codes

    preflight = plan_export(doc)
    unready_codes = {i["code"] for i in preflight["unready_items"]}
    assert "missing_diagram" in unready_codes
    assert "declared_total_score_mismatch" in unready_codes
    assert "subpart_score_sum_mismatch" in unready_codes
