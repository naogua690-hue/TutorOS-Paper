"""Round 3 targeted regression tests (P1-01/02/03/04/05/06/07 and P2-05/06/07)."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from pypdf import PdfReader

from backend.diagrams import (
    STUDENT_ONLY_IMG_PREFIX,
    TEACHER_ONLY_IMG_PREFIX,
    inspect_diagram_image,
    render_diagram,
)
from backend.draft_check import check_paper
from backend.print_rules import answer_area, print_profile
from backend.render_pdf import render_locked_document
from backend.render_word import render_word_bytes
from backend.store import PaperStore
from backend.structured import _synthesize_stats_diagram_from_passage, unpack
from backend.subject_diagrams import _coerce_angle_deg
from backend.text_parser import parse_paste_text
from backend.to_material import to_material
from backend.word_edition import read_edition
from tutoros_typst.ast import RenderProfile
from tutoros_typst.compiler.ast_compiler import ASTToTypstCompiler


def _pdf_text(raw: bytes) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(raw)).pages)


def _docx_xml(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        return zf.read("word/document.xml").decode("utf-8", errors="ignore")


# ---------------------------------------------------------------------------
# P1-06: Symbolic angle strings ("θ", "90+θ", "+θ", "-90°") never crash
# ---------------------------------------------------------------------------

def test_p1_06_symbolic_angle_strings_and_split_force_diagram(tmp_path: Path):
    assert _coerce_angle_deg("θ", base_ang=30.0) == (30.0, True)
    assert _coerce_angle_deg("+θ", base_ang=30.0) == (30.0, True)
    assert _coerce_angle_deg("-90°", base_ang=30.0) == (-90.0, False)
    assert _coerce_angle_deg("90+θ", base_ang=30.0) == (120.0, True)
    assert _coerce_angle_deg("90°+θ", base_ang=37.0) == (127.0, True)
    assert _coerce_angle_deg("θ-180", base_ang=30.0) == (-150.0, True)
    assert _coerce_angle_deg("270-θ", base_ang=30.0) == (240.0, True)
    assert _coerce_angle_deg("bad_value", base_ang=30.0, default=-90.0) == (-90.0, False)

    store = PaperStore(tmp_path / "store")
    spec = {
        "kind": "force_diagram",
        "scene": "incline",
        "angle": "θ",
        "forces": [
            {"label": "G", "angle": "-90°"},
            {"label": "N", "angle": "90+θ"},
            {"label": "f", "angle": "+θ"},
        ],
    }
    payload = {
        "title": "高中物理斜面受力测试",
        "target": {"count": 1, "points": 8},
        "sections": [
            {
                "name": "解答题",
                "type": "solution",
                "points": 8,
                "questions": [
                    {
                        "stem": "倾角为 θ 的粗糙斜面上静止一木块，画出木块的受力图。",
                        "answer": "受 G、N、f。",
                        "explanation": "三力平衡。",
                        "diagram": spec,
                    }
                ],
            }
        ],
    }
    out = unpack(json.dumps(payload, ensure_ascii=False), save_asset=store.save_asset)
    assert STUDENT_ONLY_IMG_PREFIX in out["text"]
    assert TEACHER_ONLY_IMG_PREFIX in out["text"]
    assert "未能生成" not in out.get("warning", "")

    doc = parse_paste_text(out["text"], subject_id="physics")["draft"]
    s_mat = to_material(doc, audience="student")
    t_mat = to_material(doc, audience="teacher")
    s_id = s_mat["math_items"][0]["payload"]["content"][0]["asset_id"]
    t_id = t_mat["math_items"][0]["payload"]["content"][0]["asset_id"]
    assert s_id != t_id
    s_bytes = store.get_asset(s_id)
    t_bytes = store.get_asset(t_id)
    inspect_diagram_image(s_bytes)
    inspect_diagram_image(t_bytes)
    assert s_bytes != t_bytes


# ---------------------------------------------------------------------------
# P1-03: Full-width space \u3000 pseudo-table -> real table (DOCX + Typst)
# ---------------------------------------------------------------------------

def test_p1_03_fullwidth_space_pseudo_table(tmp_path: Path):
    raw = (
        "标题：温州民营经济表\n"
        "大题：一、材料题 | 简答题 | 10\n"
        "材料：\n"
        "表 1\u3000民营经济发展数据（模拟数据）\n"
        "年份\u3000民营企业数量（万家）\u3000民营经济增加值占GDP比重\n"
        "2018\u300018\u300068%\n"
        "2021\u300024\u300070%\n"
        "2023\u300030\u300072%\n"
        "材料结束\n"
        "1. 概括表 1 反映的变化趋势。\n答案：持续增长。\n解析：读表。\n组结束\n"
    )
    doc = parse_paste_text(raw, subject_id="zj_social")["draft"]
    doc["meta"].update(id="fw_tbl", revision=1, version_digest="2" * 64, updated_at="2026-12-20T00:00:00Z")
    mat = to_material(doc, audience="student")
    docx_bytes = render_word_bytes(mat, "student")
    xml = _docx_xml(docx_bytes)
    assert "<w:tbl>" in xml or "<w:tbl " in xml

    edition = read_edition(docx_bytes, tmp_path / "assets", "温州民营经济表")
    compiled = ASTToTypstCompiler().compile(edition.ast, RenderProfile(mode="student_exam", paper="a4", columns=1))
    assert "#universal-table(" in compiled.typst_code
    assert "breakable: false" in compiled.typst_code


# ---------------------------------------------------------------------------
# P1-04: Fallback chart synthesis when passage cites "图 1" without diagram JSON
# ---------------------------------------------------------------------------

def test_p1_04_auto_synthesize_stats_diagram_when_missing(tmp_path: Path):
    passage = (
        "图 1 温州市某区外贸进出口总额变化（模拟数据，单位：亿元）\n"
        "2015年 1200\n"
        "2018年 1650\n"
        "2021年 2100\n"
        "2023年 2450\n"
    )
    spec, cleaned = _synthesize_stats_diagram_from_passage(passage, "根据图 1 概括变化趋势。")
    assert spec is not None
    assert spec["labels"] == ["2015年", "2018年", "2021年", "2023年"]
    assert spec["values"] == [1200.0, 1650.0, 2100.0, 2450.0]
    assert "2015年 1200" not in cleaned
    assert "图 1" in cleaned

    store = PaperStore(tmp_path / "store")
    payload = {
        "title": "社会材料图兜底测试",
        "target": {"count": 1, "points": 6},
        "sections": [
            {
                "name": "材料分析",
                "type": "short_answer",
                "points": 6,
                "passage": passage,
                "questions": [
                    {"stem": "根据图 1 概括变化趋势。", "answer": "持续上升。", "explanation": "读图。"}
                ],
            }
        ],
    }
    out = unpack(json.dumps(payload, ensure_ascii=False), save_asset=store.save_asset)
    assert "图：" in out["text"]
    doc = parse_paste_text(out["text"], subject_id="zj_social")["draft"]
    doc["meta"].update(id="soc_syn", revision=1, version_digest="3" * 64, updated_at="2026-12-20T00:00:00Z")

    s_pdf = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False, image_resolver=lambda blk: store.get_asset(blk["asset_id"]))
    t_pdf = render_locked_document(doc, audience="teacher", fmt="pdf", preset="a4_1", show_binding_line=False, image_resolver=lambda blk: store.get_asset(blk["asset_id"]))
    assert sum(len(p.images) for p in PdfReader(io.BytesIO(s_pdf.content)).pages) >= 1
    assert sum(len(p.images) for p in PdfReader(io.BytesIO(t_pdf.content)).pages) >= 1


# ---------------------------------------------------------------------------
# P1-05: 15-q social compact edition fits strictly on 1 page
# ---------------------------------------------------------------------------

def test_p1_05_social_15q_compact_single_page(tmp_path: Path):
    store = PaperStore(tmp_path / "store")
    bar_aid = store.save_asset(
        render_diagram({"kind": "bar", "labels": ["2015", "2018", "2021", "2023"], "values": [1200, 1650, 2100, 2450], "y_label": "亿元"})
    )
    lines = ["标题：九年级社会综合测验（45分钟）", "大题：一、判断题 | 判断题 | 2"]
    for i in range(1, 9):
        lines.extend([f"{i}. 社会判断陈述句第{i}条表述内容。", "答案：正确", "解析：史实。"])
    lines.append("大题：二、选择题 | 选择题 | 3")
    for i in range(9, 13):
        lines.extend([f"{i}. 社会单选问题第{i}题？", "A. 选项甲", "B. 选项乙", "C. 选项丙", "D. 选项丁", "答案：A", "解析：依据。"])
    lines.extend([
        "大题：三、材料分析 | 简答题 | 6",
        "材料：",
        "年份\u3000企业数量（万家）\u3000增加值占比",
        "2018\u300018\u300068%",
        "2021\u300024\u300070%",
        "2023\u300030\u300072%",
        "材料结束",
        f"图：{bar_aid} | 模拟柱状图",
        "13. 概括图表变化趋势。", "答案：持续增长。", "解析：读图。",
        "14. 分析推动增长的原因。", "答案：创新驱动。", "解析：材料。",
        "15. 提出一条发展建议。", "答案：优化环境。", "解析：要点。",
        "组结束",
    ])
    doc = parse_paste_text("\n".join(lines), subject_id="zj_social")["draft"]
    doc["meta"].update(id="soc_15_1p", revision=1, version_digest="4" * 64, updated_at="2026-12-20T00:00:00Z")
    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False, compact=True, image_resolver=lambda blk: store.get_asset(blk["asset_id"]))
    assert len(PdfReader(io.BytesIO(pdf_out.content)).pages) == 1


# ---------------------------------------------------------------------------
# P1-02: English teacher edition avoids sparse ~90% blank trailing page
# ---------------------------------------------------------------------------

def test_p1_02_english_teacher_no_orphan_tail_page():
    lines = ["标题：八年级英语综合练习（45分钟）", "大题：一、语篇语法填空 | 语法填空 | 1.5"]
    lines.extend([
        "材料：",
        "Last weekend we went to the farm. (1)____ (go) (2)____ (be) (3)____ (pick) (4)____ (clean) (5)____ (happy) "
        "(6)____ (good) (7)____ (plant) (8)____ (grow) (9)____ (we) (10)____ (but).",
        "材料结束",
    ])
    for i in range(1, 11):
        lines.extend([f"{i}. ({i})", f"答案：ans{i}", f"解析：第{i}空根据上下文时态与固定搭配填写，注意词形变化。"])
    lines.append("组结束")
    lines.append("大题：二、阅读理解 | 阅读理解 | 2.5")
    for i in range(11, 15):
        lines.extend([
            f"{i}. What did Lucy do in activity {i}?",
            "A. Option A", "B. Option B", "C. Option C", "D. Option D",
            "答案：B",
            "解析：根据原文第二段细节可以直接得出答案。",
        ])
    lines.extend([
        "大题：三、书面表达 | 书面表达 | 15",
        "15. 写一篇60-80词的英语短文介绍周末活动，包含两项活动和感受。",
        "答案：Last weekend I went to the park with my parents. We walked around the lake and took many photos. "
        "In the afternoon, I helped my mother cook dinner and made a salad. I felt tired but very happy.",
        "解析：时态一致，结构完整。",
        "评分：内容要点一：至少两项活动（3分）；内容要点二：说明感受（2分）；语言准确（4分）；时态正确（2分）；结构连贯（2分）；词数符合60-80词（2分）",
    ])
    doc = parse_paste_text("\n".join(lines), subject_id="english")["draft"]
    doc["meta"].update(id="eng_t_1p", revision=1, version_digest="5" * 64, updated_at="2026-12-20T00:00:00Z")
    pdf_out = render_locked_document(doc, audience="teacher", fmt="pdf", preset="a4_1", show_binding_line=False)
    pages = len(PdfReader(io.BytesIO(pdf_out.content)).pages)
    assert pages == 1, f"Expected English teacher edition compressed to 1 page without orphan tail, got {pages} pages"


# ---------------------------------------------------------------------------
# P1-07, P2-05, P2-06, P2-07
# ---------------------------------------------------------------------------

def test_p1_07_and_p2_05_06_07():
    # P2-07: 600-word essay gets 40 rows = 800 cells -> all 4 marks (200/400/600/800字)
    zh = print_profile("chinese")
    assert answer_area({"stem": "写一篇不少于600字的记叙文。"}, "writing", zh) == ("essay_grid", 40)

    # P1-07: reading frequency mismatch soft warning
    freq_doc = parse_paste_text(
        "标题：高中语文阅读\n"
        "大题：一、现代文阅读 | 阅读理解 | 10\n"
        "材料：\n"
        "第一段写了老宅的槐树和蝉鸣。\n\n"
        "第二段写了父亲修钟表的手艺，提到“听表”的习惯。\n"
        "材料结束\n"
        "1. 文中两次写到“听表”，请分析其作用。\n"
        "答案：表现专注。\n解析：原文。\n组结束\n",
        subject_id="chinese",
    )["draft"]
    f_warns = [w for w in check_paper(freq_doc)["warnings"] if w["code"] == "reading_frequency_mismatch"]
    assert len(f_warns) == 1 and "听表" in f_warns[0]["message"]

    # P2-06: physics light-rope check ignores valid same-side pulling ("A在左、B在右，向左拉A")
    valid_rope = parse_paste_text(
        "标题：物理连接体合法\n"
        "大题：一、计算题 | 计算题 | 8\n"
        "1. 物体 A 在左、B 在右，用轻绳相连，水平向左拉 A 使两者一起运动。\n答案：合法。\n解析：轻绳受拉。\n",
        subject_id="physics",
    )["draft"]
    assert not any(w["code"] == "physics_rope_direction" for w in check_paper(valid_rope)["warnings"])

    invalid_rope = parse_paste_text(
        "标题：物理连接体非法\n"
        "大题：一、计算题 | 计算题 | 8\n"
        "1. 物体 A 在右、B 在左，用轻绳相连，水平向左拉 A 使两者一起向左运动。\n答案：无解。\n解析：轻绳不能推。\n",
        subject_id="physics",
    )["draft"]
    assert any(w["code"] == "physics_rope_direction" for w in check_paper(invalid_rope)["warnings"])

    # P2-05: nested parent total + child steps in explanation must NOT double-count (6+2+4 != 12)
    nested_doc = parse_paste_text(
        "标题：数学大题嵌套采分\n"
        "大题：一、解答题 | 解答题 | 12\n"
        "1. 解答两问。\n"
        "答案：略\n"
        "解析：第（1）问6分：写对公式（2分），计算（4分）；第（2）问6分：列式（2分），结论（4分）。\n"
        "评分：第（1）问6分：写对公式（2分），计算（4分）；第（2）问6分：列式（2分），结论（4分）\n",
        subject_id="math",
    )["draft"]
    assert not any(w["code"] == "rubric_score_mismatch" for w in check_paper(nested_doc)["warnings"])
