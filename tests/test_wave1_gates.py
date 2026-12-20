"""Wave 1 regression tests: single-source rubric scoring, 05/06 structure gates,
non-blocking soft warnings, 20-col essay grid with milestone markers, answer areas,
blank-tail prevention, and header metadata completeness.
"""
from __future__ import annotations

from decimal import Decimal
import io
import json
import zipfile

from docx import Document
from pypdf import PdfReader
import pypdfium2 as pdfium

from backend import paper_ai
from backend.draft_check import check_paper, find_inline_blank_residuals
from backend.print_rules import answer_area, extract_duration_minutes, print_instruction, print_profile
from backend.render_pdf import render_locked_document
from backend.render_word import render_word_bytes
from backend.structured import SYSTEM, unpack
from backend.text_parser import parse_paste_text
from backend.to_material import _parse_explicit_rubric_points, to_material
from tutoros_typst.renderer.pdf_renderer import _pdf_page_stats


def _pdf_text(pdf_bytes: bytes) -> str:
    chunks: list[str] = []
    with pdfium.PdfDocument(pdf_bytes) as pdf:
        for i in range(len(pdf)):
            page = pdf[i]
            tp = page.get_textpage()
            chunks.append(tp.get_text_range() or "")
            tp.close()
            page.close()
    return "\n".join(chunks)


def _docx_text(docx_bytes: bytes) -> str:
    d = Document(io.BytesIO(docx_bytes))
    paras = [p.text for p in d.paragraphs]
    cells = [c.text for t in d.tables for r in t.rows for c in r.cells]
    return "\n".join(paras + cells)


# ---------------------------------------------------------------------------
# Goal 1: Single-source scoring (01 / 04 / 12 real patterns + conflict guard)
# ---------------------------------------------------------------------------

def test_goal1_single_source_rubric_01_04_12():
    # 01 写话: [8, 6, 6] = 20
    r01 = ["内容切题，符合图意（8分）", "语句通顺，标点正确（6分）", "书写整洁，字数达标（6分）"]
    assert _parse_explicit_rubric_points(r01, Decimal("20")) == [8, 6, 6]
    # Comma bare form for 01
    r01_bare = ["内容切题，8分", "语句通顺，6分", "书写规范，6分"]
    assert _parse_explicit_rubric_points(r01_bare, Decimal("20")) == [8, 6, 6]

    # 04 应用题: [6, 6, 6, 2] = 20 with trailing subtotals 共12分 / 共8分
    r04 = [
        "（1）列方程，得6分",
        "求解并作答，得6分，共12分。",
        "（2）计算费用，得6分",
        "得出结论，得2分，共8分。",
    ]
    assert _parse_explicit_rubric_points(r04, Decimal("20")) == [6, 6, 6, 2]
    # Bogus subtotal must fall back safely
    r04_bad = ["（1）列方程，得6分", "求解并作答，得6分，共99分。", "（2）计算费用，得6分", "得出结论，得2分。"]
    assert _parse_explicit_rubric_points(r04_bad, Decimal("20")) is None

    # 12 英语作文: [5, 5, 3, 2] = 15
    r12 = ["活动内容（5分）", "带来的变化（5分）", "感受与呼吁（3分）", "语言与结构（2分）"]
    assert _parse_explicit_rubric_points(r12, Decimal("15")) == [5, 5, 3, 2]

    cases = [
        ("01_chinese_writing", "chinese", 20, "写话", "书面表达", r01, ["8 分", "6 分"], ["7 分"]),
        ("04_math_app", "math", 20, "应用题", "解答题", r04, ["6 分", "2 分"], ["5 分"]),
        ("12_eng_writing", "english", 15, "书面表达", "书面表达", r12, ["5 分", "3 分", "2 分"], ["4 分"]),
    ]
    for doc_id, subj, pts, sec_name, sec_type, rubric, expected_tokens, forbidden_tokens in cases:
        raw = (
            f"标题：单口径回归_{doc_id}\n"
            f"大题：{sec_name} | {sec_type} | {pts}\n"
            "1. 完成本题作答。\n"
            "答案：示例答案。\n"
            "解析：按要点评分。\n"
            "评分：" + "；".join(rubric) + "\n"
        )
        doc = parse_paste_text(raw, subject_id=subj)["draft"]
        doc["meta"].update(id=doc_id, revision=1, version_digest="c" * 64, updated_at="2026-12-20T00:00:00Z")
        report = check_paper(doc)
        assert report["errors"] == []
        assert not any(w["code"] in ("rubric_score_mismatch", "rubric_render_conflict") for w in report["warnings"])

        word_out = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
        pdf_out = render_locked_document(doc, audience="teacher", fmt="pdf", preset="a4_1", show_binding_line=False)
        w_text = _docx_text(word_out.content)
        p_text = _pdf_text(pdf_out.content)
        for tok in expected_tokens:
            assert tok in w_text, f"{doc_id} docx missing {tok}"
            assert tok in p_text, f"{doc_id} pdf missing {tok}"
        for bad in forbidden_tokens:
            # Verify forbidden auto-divmod step prefix does not appear in criterion lines.
            for line in w_text.splitlines():
                if any(r[:4] in line for r in rubric):
                    assert not line.strip().startswith(bad), f"{doc_id} docx conflict line: {line}"
            for line in p_text.splitlines():
                if any(r[:4] in line for r in rubric):
                    assert not line.strip().startswith(bad), f"{doc_id} pdf conflict line: {line}"


def test_goal1_irreconcilable_rubric_hides_contradictory_left_column_and_warns():
    raw = (
        "标题：冲突评分测试\n"
        "大题：书面表达 | 书面表达 | 20\n"
        "1. 写一篇短文。\n"
        "答案：范文。\n"
        "解析：测试。\n"
        "评分：要点一（8分）；要点二（8分）；要点三（8分）\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    doc["meta"].update(id="conflict_rubric", revision=1, version_digest="d" * 64, updated_at="2026-12-20T00:00:00Z")
    report = check_paper(doc)
    assert report["errors"] == []
    assert any(w["level"] == "warning" and w["code"] in ("rubric_score_mismatch", "rubric_render_conflict") for w in report["warnings"])

    word_out = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
    d = Document(io.BytesIO(word_out.content))
    crit_lines = [p.text for p in d.paragraphs if getattr(p.style, "style_id", "") == "TOSCriterion"]
    assert crit_lines
    for line in crit_lines:
        assert not line.startswith("7 分")
        assert not line.startswith("6 分")


# ---------------------------------------------------------------------------
# Goal 2A: 05 inline-blank single-path consistency (no trailing bare numbers)
# ---------------------------------------------------------------------------

def test_goal2a_05_cloze_and_12_grammar_have_zero_residual_bare_numbers():
    raw_05 = (
        "标题：八年级英语期中复习\n"
        "大题：Grammar in Context | 完形填空 | 1\n"
        "说明：Fill in each blank with the correct form.\n"
        "材料：\n"
        "Last Sunday we (1)____ (arrive) early. A guide (2)____ (wait) for us. "
        "The show (3)____ (start) soon.\n"
        "材料结束\n"
        "1. (1)\n答案：arrived\n解析：过去时。\n"
        "2. (2)\n答案：waited\n解析：过去时。\n"
        "3. (3)\n答案：started\n解析：过去时。\n"
        "组结束\n"
        "大题：Reading | 阅读理解 | 2\n"
        "材料：\n"
        "Tom likes reading books after school every day.\n"
        "材料结束\n"
        "4. What does Tom like?\n"
        "A. Reading\nB. Running\nC. Swimming\nD. Sleeping\n"
        "答案：A\n解析：原文。\n"
        "组结束\n"
    )
    raw_12 = raw_05.replace("| 完形填空 |", "| 语法填空 |")

    for tag, raw in (("05_cloze", raw_05), ("12_grammar", raw_12)):
        doc = parse_paste_text(raw, subject_id="english")["draft"]
        doc["meta"].update(id=tag, revision=1, version_digest="e" * 64, updated_at="2026-12-20T00:00:00Z")
        word_out = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False)
        pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
        w_text = _docx_text(word_out.content)
        p_text = _pdf_text(pdf_out.content)
        assert find_inline_blank_residuals(w_text) == [], f"{tag} docx residuals: {find_inline_blank_residuals(w_text)}"
        assert find_inline_blank_residuals(p_text) == [], f"{tag} pdf residuals: {find_inline_blank_residuals(p_text)}"
        # Following reading question keeps continuous global number 4.
        assert "4." in w_text
        assert "4." in p_text


# ---------------------------------------------------------------------------
# Goal 2B: 06 duplicate section detection (non-blocking warning)
# ---------------------------------------------------------------------------

def test_goal2b_duplicate_section_warning():
    raw_06 = (
        "标题：九年级社会阶段练习\n"
        "大题：一、判断题 | 判断题 | 2\n"
        "1. 1689年英国通过《权利法案》。\n答案：正确\n解析：史实。\n"
        "大题：二、材料分析（一） | 简答题 | 6\n"
        "2. 简述启蒙运动的影响。\n答案：促进思想解放。\n解析：要点。\n"
        "大题：三、材料分析（二） | 简答题 | 6\n"
        "3. 简述工业革命的意义。\n答案：推动生产力飞跃。\n解析：要点。\n"
        "大题：五、判断题 | 判断题 | 2\n"
        "4. 瓦特改良蒸汽机。\n答案：正确\n解析：史实。\n"
    )
    doc = parse_paste_text(raw_06, subject_id="zj_social")["draft"]
    report = check_paper(doc)
    assert report["errors"] == []
    dups = [w for w in report["warnings"] if w["code"] == "duplicate_section"]
    assert len(dups) == 1
    assert "判断题" in dups[0]["message"]


# ---------------------------------------------------------------------------
# Goal 3: Non-blocking soft warnings (06/08/09 leaks, 10 bias, prompts, reasoning)
# ---------------------------------------------------------------------------

def test_goal3_cross_question_leaks_and_choice_bias_warnings():
    # 08 默写答案出现在文言选段
    doc_08 = parse_paste_text(
        "标题：九年级语文复习\n"
        "大题：古诗文默写 | 填空题 | 2\n"
        "1. 《岳阳楼记》中表达旷达胸襟的句子是：____。\n"
        "答案：不以物喜，不以己悲\n解析：默写。\n"
        "大题：文言文阅读 | 阅读理解 | 4\n"
        "材料：\n予观夫巴陵胜状，不以物喜，不以己悲，居庙堂之高则忧其民。\n材料结束\n"
        "2. 解释句意。\n答案：不因外物而喜。\n解析：翻译。\n组结束\n",
        subject_id="chinese",
    )["draft"]
    rep_08 = check_paper(doc_08)
    assert rep_08["errors"] == []
    assert any(w["level"] == "warning" and w["code"] == "cross_question_leak" for w in rep_08["warnings"])

    # 09 化学方程式印在另一道选择题选项中 + 重复方程式答案
    doc_09 = parse_paste_text(
        "标题：九年级化学专项\n"
        "大题：选择题 | 选择题 | 2\n"
        "1. 下列方程式正确的是\n"
        "A. $\\mathrm{Mg+O_2=MgO}$\n"
        "B. $\\mathrm{2NaOH+H_2SO_4=Na_2SO_4+2H_2O}$\n"
        "C. $\\mathrm{Fe+HCl=FeCl_3+H_2}$\n"
        "D. $\\mathrm{Cu+HCl=CuCl_2}$\n"
        "答案：B\n解析：酸碱中和。\n"
        "大题：填空题 | 填空题 | 2\n"
        "2. 写出氢氧化钠与稀硫酸反应的方程式：____。\n"
        "答案：$\\mathrm{2NaOH+H_2SO_4=Na_2SO_4+2H_2O}$\n解析：中和反应。\n"
        "3. 写出碳酸钠与稀盐酸反应的方程式：____。\n"
        "答案：$\\mathrm{Na_2CO_3+2HCl=2NaCl+H_2O+CO_2\\uparrow}$\n解析：复分解。\n"
        "4. 写出产生气泡的反应方程式：____。\n"
        "答案：$\\mathrm{Na_2CO_3+2HCl=2NaCl+H_2O+CO_2\\uparrow}$\n解析：同上。\n",
        subject_id="chemistry",
    )["draft"]
    rep_09 = check_paper(doc_09)
    assert rep_09["errors"] == []
    leak_nos = {w["question_no"] for w in rep_09["warnings"] if w["code"] == "cross_question_leak"}
    assert 2 in leak_nos and 3 in leak_nos

    # 06 材料原文泄漏前面选择题答案
    doc_06 = parse_paste_text(
        "标题：九年级社会练习\n"
        "大题：选择题 | 选择题 | 2\n"
        "1. 哪部法律确立了英国议会高于王权的原则？\n"
        "A. 权利法案限制王权\nB. 宅地法颁布实施\nC. 独立宣言正式发表\nD. 民法典修订完成\n"
        "答案：A\n解析：史实。\n"
        "大题：材料分析 | 简答题 | 6\n"
        "材料：\n1689年英国议会通过文件，实现权利法案限制王权，标志着君主立宪制建立。\n材料结束\n"
        "2. 概括英国政治体制变化。\n答案：确立君主立宪制。\n解析：材料概括。\n组结束\n",
        subject_id="zj_social",
    )["draft"]
    rep_06 = check_paper(doc_06)
    assert rep_06["errors"] == []
    assert any(w["code"] == "cross_question_leak" and w["question_no"] == 1 for w in rep_06["warnings"])

    # 10 选择题 4 题全 A
    doc_10 = parse_paste_text(
        "标题：高一数学函数练习\n"
        "大题：选择题 | 选择题 | 4\n"
        + "".join(
            f"{i}. 题干 {i}？\nA. 甲{i}\nB. 乙{i}\nC. 丙{i}\nD. 丁{i}\n答案：A\n解析：解析。\n"
            for i in range(1, 5)
        ),
        subject_id="math",
    )["draft"]
    rep_10 = check_paper(doc_10)
    assert rep_10["errors"] == []
    assert any(w["level"] == "warning" and w["code"] == "choice_answer_bias" for w in rep_10["warnings"])

    # Balanced ABCD produces no choice_answer_bias
    doc_bal = parse_paste_text(
        "标题：高一数学均衡练习\n"
        "大题：选择题 | 选择题 | 4\n"
        + "".join(
            f"{i}. 题干 {i}？\nA. 甲{i}\nB. 乙{i}\nC. 丙{i}\nD. 丁{i}\n答案:{'ABCD'[i-1]}\n解析：解析。\n"
            for i in range(1, 5)
        ).replace("答案:", "答案："),
        subject_id="math",
    )["draft"]
    rep_bal = check_paper(doc_bal)
    assert not any(w["code"] == "choice_answer_bias" for w in rep_bal["warnings"])

    # Gentle prompt guidance + needs_reasoning preserved
    assert "备选字" in SYSTEM and "条件" in SYSTEM and "原文" in SYSTEM
    assert "原文" in print_instruction("chinese", "reading")
    assert "备选字" in print_instruction("chinese", "short_answer")
    assert "唯一" in print_instruction("physics", "solution")
    assert paper_ai.needs_reasoning("math", "二次函数", "generate") is True
    assert paper_ai.needs_reasoning("general", "小学奥数相遇问题", "generate") is True
    assert paper_ai.needs_reasoning("physics", "牛顿定律", "generate") is True
    assert paper_ai.needs_reasoning("chemistry", "酸碱盐", "generate") is True
    assert paper_ai.needs_reasoning("zj_science", "浮力", "generate") is True
    assert paper_ai.needs_reasoning("biology", "伴X隐性遗传", "generate") is True


# ---------------------------------------------------------------------------
# Goal 4: 20-col essay grid, answer areas, blank tail prevention, header meta
# ---------------------------------------------------------------------------

def test_goal4_answer_areas_and_essay_grid_dual_engine():
    zh = print_profile("chinese")
    eng = print_profile("english")

    # 小学写话 >=30字 -> 200格 (10行方格稿纸)
    assert answer_area({"stem": "看图写话，不少于30字。"}, "writing", zh) == ("essay_grid", 10)
    assert answer_area({"stem": "写一篇不少于600字的记叙文。"}, "writing", zh)[0] == "essay_grid"
    assert answer_area({"stem": "写一篇不少于600字的记叙文。"}, "writing", zh)[1] >= 30
    assert answer_area({"stem": "写一篇不少于800字的议论文。"}, "writing", zh)[1] >= 40

    # 英语作文始终横线，绝不套中文方格稿纸
    assert answer_area({"stem": "Write an email of about 80 words."}, "writing", eng)[0] == "lines"

    # 病句修改紧凑 2 行
    assert answer_area({"section_title": "病句修改", "stem": "他穿着一件蓝上衣和一顶黄帽子。"}, "short_answer", zh) == ("lines", 2)

    # 课外阅读/现代文/文言文简答强制有答题线
    r_kind, r_lines = answer_area({"stem": "小蚂蚁明白了什么道理？", "points_value": 4}, "reading", zh)
    assert r_kind == "lines" and r_lines >= 3

    # End-to-end Word + Typst PDF for 写话(30字 -> 200字标记) + 作文(600字 -> 200/400/600字标记) + 阅读答题线 + 病句短线
    raw = (
        "标题：三年级语文综合测试（限时40分钟）\n"
        "大题：病句修改 | 简答题 | 4\n"
        "1. 修改病句：我们要养成讲卫生的好风气。\n答案：好习惯\n解析：搭配不当。\n"
        "大题：课外阅读 | 阅读理解 | 6\n"
        "材料：\n小蚂蚁搬米粒，叫来小伙伴一起搬回了家。\n材料结束\n"
        "2. 小蚂蚁明白了什么道理？\n答案：团结力量大。\n解析：原文结尾。\n组结束\n"
        "大题：看图写话 | 书面表达 | 15\n"
        "3. 请写一段话，不少于30字。\n答案：示例。\n解析：评分。\n评分：切题（5分）；通顺（5分）；规范（5分）\n"
        "大题：作文 | 书面表达 | 30\n"
        "4. 以《成长》为题，写一篇不少于600字的作文。\n答案：范文。\n解析：评分。\n评分：立意（10分）；内容（10分）；语言（10分）\n"
    )
    doc = parse_paste_text(raw, subject_id="chinese")["draft"]
    assert doc["meta"]["grade"] == "三年级"
    assert doc["meta"]["minutes"] == 40
    doc["meta"].update(id="zh_grid_test", revision=1, version_digest="f" * 64, updated_at="2026-12-20T00:00:00Z")

    word_out = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False)
    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    w_text = _docx_text(word_out.content)
    p_text = _pdf_text(pdf_out.content)
    w_compact = w_text.replace(" ", "").replace("\u00a0", "")
    p_compact = p_text.replace(" ", "").replace("\u00a0", "")
    for mark in ("200字", "400字", "600字"):
        assert mark in w_compact, f"DOCX missing {mark}: {w_text}"
        assert mark in p_compact, f"PDF missing {mark}: {p_text}"
    assert "800字" not in p_compact, f"600-word essay should not jump to 800字: {p_text}"
    # Verify header metadata in both Word & PDF
    assert "40" in w_text and "分钟" in w_text
    assert "40" in p_text and "分钟" in p_text


def test_goal4_header_metadata_and_duration_extraction():
    assert extract_duration_minutes("六年级英语小测 15分钟") == 15
    assert extract_duration_minutes("期中练习（30 分钟）") == 30
    assert extract_duration_minutes("限时40分钟") == 40
    assert extract_duration_minutes("时长：25分钟") == 25

    raw = (
        "标题：Daily Life and Activities\n"
        "说明：限时15分钟完成下列练习。\n"
        "大题：选择题 | 选择题 | 2\n"
        "1. She ____ to school every day.\nA. go\nB. goes\nC. going\nD. went\n答案：B\n解析：三单。\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    doc["meta"]["grade"] = "六年级"
    assert doc["meta"]["minutes"] == 15
    doc["meta"].update(id="meta_en_03", revision=1, version_digest="1" * 64, updated_at="2026-12-20T00:00:00Z")

    word_out = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False)
    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    w_text = _docx_text(word_out.content)
    p_text = _pdf_text(pdf_out.content)
    for token in ("六年级", "英语", "15"):
        assert token in w_text, f"DOCX header missing {token}"
        assert token in p_text, f"PDF header missing {token}"

    # structured.unpack extracts plain-language duration when target.minutes is null
    payload = json.dumps({
        "title": "随堂小练",
        "target": {"count": 1, "points": 2, "minutes": None},
        "sections": [{"name": "填空", "type": "fill", "points": 2, "questions": [{"stem": "1+1=____", "answer": "2", "explanation": "加法"}]}],
    }, ensure_ascii=False)
    unpacked = unpack(payload, raw_requirement="六年级数学，限时25分钟的小练")
    assert unpacked["minutes"] == 25


def test_goal4_no_blank_tail_page_on_stress_math_paper():
    raw = (
        "标题：高一数学函数拔高练习\n"
        "大题：选择题 | 选择题 | 4\n"
        + "".join(
            f"{i}. 已知奇函数 $f(x)$ 在 $\\mathbb{{R}}$ 上递增，求解不等式条件 {i}。\n"
            "A. $a>1/3$\nB. $a<1/3$\nC. $a=1/3$\nD. $a\\ge 1$\n答案：A\n解析：单调性。\n"
            for i in range(1, 5)
        )
        + "大题：填空题 | 填空题 | 4\n"
        + "".join(
            f"{i}. 求函数 $y=x+\\frac{{1}}{{x}}$ 在 $x>0$ 时的最小值（练习 {i}）：____。\n答案：2\n解析：基本不等式。\n"
            for i in range(5, 9)
        )
        + "大题：解答题 | 解答题 | 16\n"
        "9. 已知某商店购买 A、B 两种笔记本共 25 本，共用去 260 元，其中 A 每本 12 元，B 每本 8 元。\n"
        "（1）求 A、B 各购买了多少本？\n"
        "（2）若每本均打八折，可节省多少钱？\n"
        "答案：A 15本，B 10本；节省 44 元。\n"
        "解析：列一元一次方程。\n"
        "评分：（1）列方程，得6分；求解作答，得6分，共12分。；（2）计算费用，得2分；结论，得2分，共4分。\n"
        "10. 已知矩形围栏总长 $3x+2y=24$。\n"
        "（1）写出面积 $S$ 关于 $x$ 的表达式；\n"
        "（2）求面积最大值及取等条件。\n"
        "答案：$S=12x-\\frac{3}{2}x^2$；最大值 24。\n"
        "解析：二次函数配方法。\n"
        "评分：（1）表达式，得8分；（2）最大值，得8分。\n"
    )
    doc = parse_paste_text(raw, subject_id="math")["draft"]
    doc["meta"].update(id="math_stress_10", revision=1, version_digest="2" * 64, updated_at="2026-12-20T00:00:00Z")
    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    pages, _tail_chars, is_blank = _pdf_page_stats(pdf_out.content)
    assert pages >= 1
    assert not is_blank, f"Rendered PDF has a blank tail page ({pages} pages)"
