"""Wave 1 regression tests covering Modules A, B, C, D, and E (16 P1 fixes)."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from backend import paper_ai
from backend.diagrams import (
    STUDENT_ONLY_IMG_PREFIX,
    TEACHER_ONLY_IMG_PREFIX,
    build_split_diagram_specs,
    render_diagram,
    sanitize_diagram_contract,
    stem_asks_intercepts_without_figure,
)
from backend.docx_helpers import _stem_blocks
from backend.draft_check import NEAR_DUP_THRESHOLD, check_paper, stem_similarity
from backend.print_rules import (
    ESSAY_CELL_MM,
    ESSAY_COLUMNS,
    answer_area,
    essay_cell_mm,
    estimate_recommended_minutes,
    print_instruction,
    print_profile,
)
from backend.render_pdf import render_locked_document
from backend.render_word import _native, _split_math_steps, _split_teacher_essay_lines
from backend.store import PaperStore
from backend.structured import SYSTEM, unpack
from backend.subject_diagrams import _nice_scale, resolve_incline_force_angle
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


def _docx_all_text(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        return zf.read("word/document.xml").decode("utf-8", errors="ignore")


def _docx_image_count(raw: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        return sum(1 for n in zf.namelist() if n.startswith("word/media/"))


def _pdf_all_text(raw: bytes) -> str:
    reader = PdfReader(io.BytesIO(raw))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


# ---------------------------------------------------------------------------
# Module A: Essay grid physical sizing >= 8.0mm, 100/200/400/600/800字, >= 6pt gap
# ---------------------------------------------------------------------------

def test_module_a_essay_grid_physical_floor_and_milestones():
    assert ESSAY_CELL_MM >= 8.0
    for compact in (False, True):
        prof = print_profile("chinese", compact=compact)
        assert ESSAY_COLUMNS * ESSAY_CELL_MM <= 210 - 2 * prof["margin_x_mm"]
        for rows in (10, 13, 30, 39, 49):
            assert essay_cell_mm("请写一篇不少于800字的议论文。", "要求：立意自定。", prof, rows) >= 8.0

    raw = (
        "标题：语文作文格尺寸验收\n"
        "大题：看图写话 | 书面表达 | 15\n"
        "1. 看图写一段话，不少于100字。\n答案：示例写话。\n解析：语句通顺。\n"
        "评分：内容完整（5分）；语句通顺（5分）；书写规范（5分）\n"
        "大题：作文 | 书面表达 | 50\n"
        "2. 写一篇不少于800字的记叙文。\n答案：范文略。\n解析：结构完整。\n"
        "评分：立意（20分）；内容（20分）；语言（10分）\n"
    )
    doc = parse_paste_text(raw, subject_id="chinese")["draft"]
    doc["meta"].update(id="mod_a_test", revision=1, version_digest="a" * 64, updated_at="2026-12-20T00:00:00Z")

    word_out = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False)
    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)

    # Check actual cell height >= 8.0mm in DOCX TOSEssay tables
    wdoc = Document(io.BytesIO(word_out.content))
    essay_tables = [t for t in wdoc.tables if getattr(t.style, "style_id", "") == "TOSEssay"]
    assert len(essay_tables) == 2
    for tbl in essay_tables:
        first_row = tbl.rows[0]
        assert round(first_row.height.mm, 2) >= 8.0

    w_compact = _docx_all_text(word_out.content).replace(" ", "")
    p_compact = _pdf_all_text(pdf_out.content).replace(" ", "")
    for mark in ("100字", "200字", "400字", "600字", "800字"):
        assert mark in w_compact, f"DOCX missing {mark}"
        assert mark in p_compact, f"PDF missing {mark}"

    # Verify prompt-to-grid gap >= 6pt in Word and Typst template
    typ = Path("tutoros_typst/templates/components/answer_area.typ").read_text(encoding="utf-8")
    assert "v(8pt)" in typ
    # Word sets space_after >= 8pt on stem paragraph immediately before essay grid
    body_elems = list(wdoc.element.body)
    found_stem_gap = False
    for i, el in enumerate(body_elems[:-1]):
        if body_elems[i + 1].tag.endswith("}tbl") and el.tag.endswith("}p"):
            text = "".join(el.itertext())
            if "不少于800字" in text:
                sp = el.find(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}spacing")
                assert sp is not None
                after_twips = int(sp.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}after", "0"))
                assert after_twips >= 120  # >= 6pt (1pt = 20 twips)
                found_stem_gap = True
    assert found_stem_gap

    # Ensure no blank trailing page in PDF
    from tutoros_typst.renderer.pdf_renderer import _pdf_page_stats
    pages, _tail_chars, is_blank = _pdf_page_stats(pdf_out.content)
    assert pages >= 2
    assert not is_blank


# ---------------------------------------------------------------------------
# Module B: Force angles, student/teacher image split, function anti-leak, bar headroom
# ---------------------------------------------------------------------------

def test_module_b_force_diagram_physics_and_split(tmp_path: Path):
    # Canonical physics angles for left-to-right incline rising at 30 deg
    assert resolve_incline_force_angle("G", 30, -90) == -90.0
    assert resolve_incline_force_angle("N", 30, 60) == 120.0  # corrects mistaken 60 -> 120
    assert resolve_incline_force_angle("f", 30, 150) == 30.0  # corrects mistaken 150 -> +30 (up-slope)
    assert resolve_incline_force_angle("f", 30, -150) == -150.0  # preserves intentional down-slope friction
    assert resolve_incline_force_angle("f", 30, 30, friction_dir="down") == -150.0

    # Student gets base scene (no force arrows); teacher gets full force-vector diagram
    force_spec = {
        "kind": "force_diagram",
        "scene": "incline",
        "angle": 30,
        "forces": [
            {"label": "G", "angle": -90},
            {"label": "N", "angle": 120},
            {"label": "f", "angle": 30},
        ],
    }
    s_spec, t_spec, _notes = build_split_diagram_specs(force_spec, stem="物块静止在斜面上，求受力。")
    assert s_spec is not None and s_spec["show_forces"] is False
    assert t_spec is not None and t_spec["show_forces"] is True
    s_png = render_diagram(s_spec, alt="student")
    t_png = render_diagram(t_spec, alt="teacher")
    assert s_png != t_png  # student and teacher images genuinely differ

    # End-to-end unpack -> Word & PDF: student has 1 base img, teacher has 1 vector img (not 0!)
    store = PaperStore(tmp_path / "store")
    payload = {
        "title": "物理斜面受力测试",
        "target": {"count": 1, "points": 8},
        "sections": [
            {
                "name": "解答题",
                "type": "solution",
                "points": 8,
                "questions": [
                    {
                        "stem": "倾角30°斜面上静止一物块，请画出受力分析图。",
                        "answer": "受 G、N、f。",
                        "explanation": "G 竖直向下，N 垂直斜面向上，f 沿斜面向上。",
                        "diagram": force_spec,
                    }
                ],
            }
        ],
    }
    unpacked = unpack(json.dumps(payload, ensure_ascii=False), save_asset=store.save_asset)
    assert STUDENT_ONLY_IMG_PREFIX in unpacked["text"]
    assert TEACHER_ONLY_IMG_PREFIX in unpacked["text"]
    doc = parse_paste_text(unpacked["text"], subject_id="physics")["draft"]
    doc["meta"].update(id="phys_split", revision=1, version_digest="b" * 64, updated_at="2026-12-20T00:00:00Z")

    s_mat = to_material(doc, audience="student")
    t_mat = to_material(doc, audience="teacher")
    s_img_id = s_mat["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["content"][0]["asset_id"]
    t_img_id = t_mat["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["content"][0]["asset_id"]
    assert s_img_id != t_img_id

    s_docx = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False, image_resolver=lambda blk: store.get_asset(blk["asset_id"]))
    t_docx = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False, image_resolver=lambda blk: store.get_asset(blk["asset_id"]))
    assert _docx_image_count(s_docx.content) == 1
    assert _docx_image_count(t_docx.content) == 1

    # Verify student & teacher DOCX embedded image bytes differ (base vs full vector)
    with zipfile.ZipFile(io.BytesIO(s_docx.content)) as szf, zipfile.ZipFile(io.BytesIO(t_docx.content)) as tzf:
        s_media = [szf.read(n) for n in szf.namelist() if n.startswith("word/media/")]
        t_media = [tzf.read(n) for n in tzf.namelist() if n.startswith("word/media/")]
        assert s_media[0] != t_media[0]

    t_pdf = render_locked_document(doc, audience="teacher", fmt="pdf", preset="a4_1", show_binding_line=False, image_resolver=lambda blk: store.get_asset(blk["asset_id"]))
    t_reader = PdfReader(io.BytesIO(t_pdf.content))
    assert sum(len(p.images) for p in t_reader.pages) >= 1


def test_module_b_function_intercept_anti_leak_and_bar_headroom(tmp_path: Path):
    fn_stem = "求一次函数 y=2x-4 与坐标轴的交点坐标。"
    assert stem_asks_intercepts_without_figure(fn_stem) is True
    assert stem_asks_intercepts_without_figure("如图，求一次函数 y=2x-4 与坐标轴的交点。") is False

    fn_spec = {
        "kind": "function",
        "expression": "2*x-4",
        "x_range": [-2, 5],
        "y_range": [-5, 5],
        "points": [{"x": 2, "y": 0, "label": "(2,0)"}, {"x": 0, "y": -4, "label": "(0,-4)"}],
        "mark_intercepts": True,
    }
    # Direct sanitize removes exact ticks/grid/coordinates and relabels points to A/B
    cleaned = sanitize_diagram_contract(fn_spec, stem=fn_stem)
    assert cleaned["hide_ticks"] is True
    assert cleaned["grid"] is False
    assert cleaned["mark_intercepts"] is False
    assert cleaned["equal_aspect"] is True
    assert [p["label"] for p in cleaned["points"]] == ["A", "B"]

    # Split mode hides student figure entirely when stem does not say "如图", embeds full teacher figure
    s_spec, t_spec, _notes = build_split_diagram_specs(fn_spec, stem=fn_stem)
    assert s_spec is None
    assert t_spec is not None and t_spec["hide_ticks"] is False

    # Bar chart headroom for peak = 7600 must be >= 15% above peak
    y_max, _cnt, _step = _nice_scale(7600 * 1.18, ticks=4)
    assert y_max >= 7600 * 1.15

    bar_png = render_diagram({"kind": "bar", "labels": ["2021", "2022", "2023"], "values": [6200, 6900, 7600], "y_label": "亿元"})
    assert len(bar_png) > 1000


# ---------------------------------------------------------------------------
# Module C: Near-duplicate detection & supplement count truncation
# ---------------------------------------------------------------------------

def test_module_c_near_dup_warning_and_supplement_truncation():
    raw = (
        "标题：社会综合练习\n"
        "大题：一、判断题 | 判断题 | 2\n"
        "1. 温州民营经济是地方经济的重要支柱产业。\n答案：正确\n解析：表述准确。\n"
        "2. 温州民营经济是地方经济的重要支柱。\n答案：正确\n解析：近义重复。\n"
        "3. 海上丝绸之路推动了东西方贸易交流。\n答案：正确\n解析：史实。\n"
    )
    doc = parse_paste_text(raw, subject_id="zj_social")["draft"]
    report = check_paper(doc)
    assert report["errors"] == []
    dups = [w for w in report["warnings"] if w["code"] == "duplicate_stem"]
    assert len(dups) == 1
    assert "高度相似" in dups[0]["message"]
    assert stem_similarity("温州民营经济是地方经济的重要支柱产业", "温州民营经济是地方经济的重要支柱") >= NEAR_DUP_THRESHOLD

    # Truncation ONLY when truncate_count=True
    payload = {
        "title": "补题",
        "target": {"count": 5, "points": 16},
        "sections": [
            {
                "name": "判断题",
                "type": "true_false",
                "points": 2,
                "questions": [
                    {"stem": f"测试陈述题第{i}条。", "answer": "正确", "explanation": "说明。"}
                    for i in range(1, 9)
                ],
            }
        ],
    }
    truncated = unpack(json.dumps(payload, ensure_ascii=False), limits={"count": 5, "truncate_count": True})
    assert "5. " in truncated["text"] and "6. " not in truncated["text"]
    assert "已按目标数量自动截断保留前 5 题" in truncated["warning"]

    normal = unpack(json.dumps(payload, ensure_ascii=False), limits={"count": 5})
    assert "8. " in normal["text"]


# ---------------------------------------------------------------------------
# Module D: Workload model & reasoning preserved
# ---------------------------------------------------------------------------

def test_module_d_workload_model_and_science_reasoning():
    assert paper_ai.needs_reasoning("math", "小学奥数行程问题", "generate") is True
    assert paper_ai.needs_reasoning("physics", "斜面受力", "generate") is True
    assert paper_ai.needs_reasoning("chemistry", "化学平衡", "generate") is True
    assert paper_ai.needs_reasoning("zj_science", "电路", "generate") is True
    assert paper_ai.needs_reasoning("biology", "遗传概率计算", "generate") is True

    raw = (
        "标题：高一语文期中测试（50分钟）\n"
        "大题：一、现代文阅读 | 阅读理解 | 10\n"
        "1. 分析人物形象。\n答案：要点。\n解析：原文。\n"
        "2. 赏析划线句子。\n答案：要点。\n解析：修辞。\n"
        "3. 结合全文谈谈启示。\n答案：要点。\n解析：开放题。\n"
        "大题：二、写作 | 书面表达 | 60\n"
        "4. 请写一篇不少于600字的记叙文。\n答案：范文。\n解析：评分。\n"
    )
    doc = parse_paste_text(raw, subject_id="chinese")["draft"]
    low, high = estimate_recommended_minutes(doc)
    assert 55 <= low <= 65 and 65 <= high <= 75
    report = check_paper(doc)
    dur_warns = [w for w in report["warnings"] if w["code"] == "duration_underestimated"]
    assert len(dur_warns) == 1

    assert "无语病" in print_instruction("chinese", "short_answer")
    assert "模拟数据" in print_instruction("zj_social", "short_answer")
    assert "轻绳只能承受拉力" in print_instruction("physics", "solution")
    assert "分步/小问采分点" in SYSTEM


# ---------------------------------------------------------------------------
# Module E: Bare underscore variables, English essay semicolons, pseudo-tables, math steps
# ---------------------------------------------------------------------------

def test_module_e_formatting_fixes():
    phys = print_profile("physics")
    rendered = _native("由 m_A、F_1 和 a_1 = a_2 可得结果。", phys)
    assert "$m_{A}$" in rendered
    assert "$F_{1}$" in rendered
    assert "$a_{1}$" in rendered
    assert "$a_{2}$" in rendered

    eng_essay = "Dear Tom,；I am glad to tell you about my weekend plan for the coming Saturday.；Best wishes, Li Hua"
    lines = _split_teacher_essay_lines(eng_essay)
    assert len(lines) == 3
    assert "；" not in "".join(lines)

    pseudo = "年份\t民营增加值(亿元)\t占比(%)\n2021\t6200\t70.1\n2022\t6900\t70.8\n2023\t7600\t71.5"
    blocks = list(_stem_blocks(pseudo))
    assert len(blocks) == 1 and isinstance(blocks[0], tuple)
    headers, rows = blocks[0]
    assert headers == ["年份", "民营增加值(亿元)", "占比(%)"]
    assert len(rows) == 3

    steps = _split_math_steps("（1）由已知得 x=2。（2）代入方程求得 y=5。")
    assert len(steps) == 2

    tbl_typ = Path("tutoros_typst/templates/components/table.typ").read_text(encoding="utf-8")
    assert "breakable: false" in tbl_typ
