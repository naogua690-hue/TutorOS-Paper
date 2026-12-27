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


def test_multiline_indented_subpart_answers_never_leak_into_student_subparts():
    from backend.draft_check import check_paper
    from backend.stem_verifier import verify_deterministic_gates

    raw = """标题：八年级社会综合试卷
大题：综合材料分析题 | 简答题 | 14
材料：
某山区县森林覆盖率变化材料。
材料结束
28. （1）概括森林覆盖率的变化特点。（4分）
（2）说明该县河流的水文特征。（4分）
（3）提出两条合理措施并说明理由。（6分）
分值：14
答案：（1）2019—2023年森林覆盖率逐年提高。
  （2）河流短小、落差大、水流急。
  （3）示例：①植树造林；②修建水库。
解析：依据八上中国地理分析。
组结束
试卷结束
"""
    parsed = parse_paste_text(raw, subject_id="social")
    assert parsed["summary"]["missing_answer_count"] == 0
    q = parsed["draft"]["sections"][0]["groups"][0]["questions"][0]
    assert q["stem"] == ""
    assert len(q["subparts"]) == 3
    assert [sp.get("points_value") for sp in q["subparts"]] == [4, 4, 6]
    assert q["points_value"] == 14
    assert all("森林覆盖率逐年提高" not in sp["stem"] and "植树造林" not in sp["stem"] and "河流短小" not in sp["stem"] for sp in q["subparts"])
    joined_ans = "\n".join(q["answers"])
    assert "森林覆盖率逐年提高" in joined_ans
    assert "河流短小" in joined_ans
    assert "植树造林" in joined_ans
    chk = check_paper(parsed["draft"])
    assert not any(iss["code"] in ("missing_stem", "score_check", "missing_answer") for iss in chk["issues"])
    gate = verify_deterministic_gates(parsed["draft"])
    assert gate["p0_count"] == 0 and gate["p1_count"] == 0


def test_assembly_skips_unsolicited_function_diagram_without_figure_ref():
    called = []

    def _recording_render(spec, **kwargs):
        called.append(spec.get("kind"))
        return [("a" * 64, "函数图")], []

    payload = {
        "title": "九年级数学测试",
        "target": {"count": 2, "points": 16, "minutes": 40},
        "sections": [
            {
                "name": "解答题",
                "type": "solution",
                "points": 8,
                "instruction": "写出解答过程。",
                "questions": [
                    {
                        "stem": "用一段长为20m的篱笆围成矩形花圃（墙长8m），设垂直于墙的一边长为x m，求面积S关于x的函数关系式及最大值。",
                        "answer": "S=-2x^2+20x，最大面积48",
                        "explanation": "由墙长限制得6<=x<10。",
                        "diagram": {"kind": "function", "expression": "-2*x**2+20*x", "x_range": [0, 10], "y_range": [0, 55]},
                    },
                    {
                        "stem": "如图，抛物线 $y=-x^2+2x+3$ 与x轴交于A、B两点，求顶点坐标。",
                        "answer": "(1,4)",
                        "explanation": "配方得顶点。",
                        "diagram": {"kind": "function", "expression": "-x**2+2*x+3", "x_range": [-2, 4], "y_range": [-1, 5]},
                    },
                ],
            }
        ],
    }
    res = assemble(json.dumps(payload, ensure_ascii=False), render_diagram=_recording_render)
    assert len(called) == 1
    assert any("跳过未要求的函数图" in w for w in res.get("warnings", []))
    assert res["text"].count("图：") == 1


def test_stem_verifier_does_not_flag_chinese_reading_subjective_questions_as_choice():
    from backend.stem_verifier import verify_deterministic_gates

    raw = """标题：九年级语文综合试卷
大题：现代文阅读 | 阅读理解 | 4
材料：
一间四楼拐角的琴房，门牌掉了，靠墙立着一架旧钢琴。
材料结束
1. 下列关于文章内容的理解，不正确的一项是
A. 琴房在四楼拐角
B. 琴房门牌完好无损
C. 屋里立着一架旧钢琴
D. 琴房陈设简单
答案：B
2. 结合全文，分析开篇描写旧琴房细节的作用。
答案：为下文写旧琴搬迁作铺垫，烘托惜别之情。
组结束
试卷结束
"""
    parsed = parse_paste_text(raw, subject_id="chinese")
    gate = verify_deterministic_gates(parsed["draft"])
    assert gate["p0_count"] == 0, gate["issues"]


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


def test_assembly_merges_varied_points_material_sections():
    payload = {
        "title": "八年级社会综合试卷",
        "target": {"count": 2, "points": 26, "minutes": 60},
        "sections": [
            {
                "name": "综合材料分析题（材料一）",
                "type": "short_answer",
                "points": 12,
                "instruction": "阅读材料回答问题。",
                "passage": "材料一内容",
                "questions": [{"stem": "结合材料一作答。", "answer": "要点一", "explanation": "解析一"}],
            },
            {
                "name": "综合材料分析题（材料二）",
                "type": "short_answer",
                "points": 14,
                "instruction": "阅读材料回答问题。",
                "passage": "材料二内容",
                "questions": [{"stem": "结合材料二作答。", "answer": "要点二", "explanation": "解析二"}],
            },
        ],
    }
    res = assemble(json.dumps(payload, ensure_ascii=False), render_diagram=_dummy_render_diagram)
    parsed = parse_paste_text(res["text"], subject_id="social")
    assert len(parsed["draft"]["sections"]) == 1
    qs = [q for g in parsed["draft"]["sections"][0]["groups"] for q in g["questions"]]
    scores = [q.get("points_value") or parsed["draft"]["sections"][0]["score_each"] for q in qs]
    assert scores == [12, 14]
    assert sum(scores) == 26


def test_figures_support_string_year_timeline_zero_incline_and_dict_circle():
    from backend.diagrams import render_diagram

    tl = render_diagram(
        {
            "kind": "timeline",
            "events": [
                {"year": "1919", "label": "五四运动"},
                {"year": "1921", "label": "中共一大"},
                {"year": "1927", "label": "井冈山革命根据地建立"},
                {"year": "1935", "label": "遵义会议"},
                {"year": "1949", "label": "渡江战役"},
            ],
        }
    )
    assert tl[:8] == b"\x89PNG\r\n\x1a\n"

    fd = render_diagram(
        {
            "kind": "force_diagram",
            "scene": "incline",
            "angle": 0,
            "forces": [{"label": "G", "angle": -90}, {"label": "N", "angle": 90}],
        }
    )
    assert fd[:8] == b"\x89PNG\r\n\x1a\n"

    circ = render_diagram(
        {
            "kind": "circle",
            "center": {"x": 0, "y": 0},
            "radius": 10,
            "points": [
                {"name": "A", "x": -8, "y": 6},
                {"name": "B", "x": 8, "y": 6},
                {"name": "C", "x": 0, "y": 10},
            ],
            "extra_segments": ["AB", "OC"],
        }
    )
    assert circ[:8] == b"\x89PNG\r\n\x1a\n"


def test_backsim_supported_in_math_syntax_and_omml():
    from backend.math_omml import SYMBOLS
    from backend.quality.math_syntax import check_math_syntax

    assert SYMBOLS.get("backsim") == "∽"
    assert check_math_syntax(r"求证：$\triangle ACD \backsim \triangle ABC$") == []


def test_stem_verifier_pipe_separated_numbered_subparts_match():
    from backend.verification.equivalence import _answers_match

    assert _answers_match(
        ["(1)反射；虚", "(2)空气；响度", "(3)68 m"],
        "(1)反射；虚 | (2)空气；响度 | (3)68 m",
        is_choice=False,
        options=[],
    ) is True
    assert _answers_match(
        [r"$y=-\frac{1}{2}x^2+x+4$；顶点坐标为 $(1,\frac{9}{2})$，最大值为 $\frac{9}{2}$"],
        r"(1)$y=-\frac{1}{2}x^2+x+4$；(2)$(1,\frac{9}{2})$，$\frac{9}{2}$",
        is_choice=False,
        options=[],
    ) is True


def test_humanities_full_papers_enable_reasoning():
    chinese_prompt = "学科：语文 ｜ 年级：九年级下\n目标总量：18 小题，120 分\n1. 积累 | type=short_answer\n2. 阅读 | type=reading"
    social_prompt = "学科：社会 ｜ 年级：八年级上\n目标总量：24 小题，100 分\n1. 选择题 | type=choice\n2. 综合题 | type=short_answer"
    small_quiz = "学科：语文\n【本次教师原话（最高优先）】出一份5题随堂小测默写"
    assert needs_reasoning("chinese", chinese_prompt) is True
    assert needs_reasoning("zj_social", social_prompt) is True
    assert needs_reasoning("chinese", small_quiz) is False
    # Full exam mentioning 默写 in requirement or method cards must NOT be misclassified as small quiz
    chinese_v2_prompt = (
        "【一、本次命题规格】\n学科：语文 ｜ 年级：九年级下\n"
        "【本次教师原话（最高优先）】浙江九年级下册语文期末综合模拟卷（120分），含古诗文默写与阅读写作。\n\n"
        "【三、本题卷命题硬红线与题型方法】\n- 古诗文默写逐字核对"
    )
    social_v2_prompt = (
        "【一、本次命题规格】\n学科：社会 ｜ 年级：八年级上\n"
        "【本次教师原话（最高优先）】浙江八年级上册社会期末综合模拟卷（100分）。\n\n"
        "【三、本题卷命题硬红线与题型方法】\n- 避免死记硬背式纯概念默写"
    )
    assert needs_reasoning("chinese", chinese_v2_prompt) is True
    assert needs_reasoning("social", social_v2_prompt) is True
