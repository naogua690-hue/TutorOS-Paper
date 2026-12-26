"""Regression tests for Attempt 16 prompt, assembly, reasoning, and parser root-cause fixes."""
from __future__ import annotations

import json

from backend.generation.assembly import assemble
from backend.generation.reasoning import needs_reasoning
from backend.text_parser import parse_paste_text


def _dummy_render_diagram(*args, **kwargs):
    return [], []


def test_chinese_shared_passage_subpart_answer_not_hijacked():
    raw = """标题：九年级语文期中测试卷
大题：现代文阅读 | 阅读理解 | 6
材料：
这是一段用于测试的现代文阅读材料，包含人物动作与心理描写。
材料结束
13. 阅读材料，完成下列两小题。（6分）
(1) 请概括材料的主要内容。（3分）
(2) 赏析文中画线句的表达效果。（3分）
答案：（1）概括了人物在困境中坚持的故事；（2）运用动作描写表现人物坚定品质。
 （补充）言之成理即可酌情给分。
解析：紧扣文本细节分点作答。
组结束
试卷结束
"""
    parsed = parse_paste_text(raw, subject_id="chinese")
    assert parsed["summary"]["missing_answer_count"] == 0
    qs = parsed["draft"]["sections"][0]["groups"][0]["questions"]
    assert len(qs) == 1
    assert len(qs[0]["answers"]) >= 1
    assert "概括" in " ".join(qs[0]["answers"])


def test_assembly_merges_reading_passages_and_strips_double_number():
    payload = {
        "title": "七年级下册英语期中综合试卷",
        "target": {"count": 3, "points": 19, "minutes": 90},
        "sections": [
            {
                "name": "阅读理解（A篇）",
                "type": "reading",
                "points": 2,
                "instruction": "阅读下列短文，从每题所给的四个选项中选出最佳选项。",
                "passage": "Paragraph one.\n\nParagraph two.\n\nParagraph three.",
                "questions": [
                    {
                        "stem": "What is the main idea?",
                        "options": ["Option A", "Option B", "Option C", "Option D"],
                        "answer": "A",
                        "explanation": "Paragraph one states it clearly.",
                    }
                ],
            },
            {
                "name": "阅读理解（B篇）",
                "type": "reading",
                "points": 2,
                "instruction": "阅读下列短文，从每题所给的四个选项中选出最佳选项。",
                "passage": "Second passage para 1.\n\nSecond passage para 2.\n\nSecond passage para 3.",
                "questions": [
                    {
                        "stem": "Why did Tom leave early?",
                        "options": ["Because of rain", "Because of wind", "Because of snow", "Because of fog"],
                        "answer": "B",
                        "explanation": "Para 2 mentions the wind.",
                    }
                ],
            },
            {
                "name": "书面表达",
                "type": "writing",
                "points": 15,
                "instruction": "根据提示写一篇短文。",
                "questions": [
                    {
                        "stem": "3. Write an email to your friend about your school trip.",
                        "answer": "Dear Tom, I had a great trip...",
                        "explanation": "范文覆盖全部要点。",
                        "rubric": ["要点齐全 9分", "语言流畅 6分"],
                    }
                ],
            },
        ],
    }
    res = assemble(json.dumps(payload, ensure_ascii=False), render_diagram=_dummy_render_diagram)
    text = res["text"]
    assert text.count("大题：阅读理解 | 阅读理解 | 2") == 1
    assert "大题：阅读理解（B篇）" not in text
    assert "A篇\nParagraph one." in text
    assert "B篇\nSecond passage para 1." in text
    assert "3. Write an email" in text
    assert "3. 3." not in text


def test_humanities_full_papers_enable_reasoning():
    chinese_prompt = "学科：语文 ｜ 年级：九年级下\n目标总量：18 小题，120 分\n1. 积累 | type=short_answer\n2. 阅读 | type=reading"
    social_prompt = "学科：社会 ｜ 年级：八年级上\n目标总量：24 小题，100 分\n1. 选择题 | type=choice\n2. 综合题 | type=short_answer"
    small_quiz = "学科：语文\n【本次教师原话（最高优先）】出一份5题随堂小测默写"
    assert needs_reasoning("chinese", chinese_prompt) is True
    assert needs_reasoning("zj_social", social_prompt) is True
    assert needs_reasoning("chinese", small_quiz) is False
