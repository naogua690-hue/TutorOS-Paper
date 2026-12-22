"""Round 4 targeted regression tests (P1-01/02/03/04/05 and P2-02/04/07)."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from pypdf import PdfReader

from backend.diagrams import render_diagram
from backend.draft_check import check_paper
from backend.print_rules import answer_area, print_profile
from backend.render_pdf import render_locked_document
from backend.render_word import _native, render_word_bytes
from backend.store import PaperStore
from backend.structured import SYSTEM, unpack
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
# P1-01 / P1-5: Social compact mode preserves writable floor (>=3 lines, >=6mm)
# and stays honest (1-2 pages without crushing handwriting into unusable slits)
# ---------------------------------------------------------------------------

def test_p1_01_social_compact_answer_lines_and_1page(tmp_path: Path):
    c_prof = print_profile("zj_social", compact=True)
    u_prof = print_profile("zj_social", compact=True, ultra_compact=True)
    assert c_prof["answer_mm"] >= 6.5
    assert u_prof["answer_mm"] >= 6.0
    assert answer_area({"stem": "概括变化趋势。", "points_value": 6}, "short_answer", c_prof) == ("lines", 3)
    assert answer_area({"stem": "分析原因。", "points_value": 6}, "reading", c_prof) == ("lines", 3)
    assert answer_area({"stem": "谈谈你的看法。", "points_value": 6}, "general", c_prof) == ("lines", 3)

    store = PaperStore(tmp_path / "store")
    bar_aid = store.save_asset(
        render_diagram({"kind": "bar", "labels": ["2015", "2018", "2021", "2023"], "values": [1200, 1650, 2100, 2450], "y_label": "亿元"})
    )
    lines = ["标题：九年级社会综合测验（45分钟）", "大题：一、判断题 | 判断题 | 2"]
    for i in range(1, 8):
        lines.extend([f"{i}. 社会判断陈述句第{i}条表述内容。", "答案：正确", "解析：史实。"])
    lines.append("大题：二、选择题 | 选择题 | 3")
    for i in range(8, 12):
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
        "12. 概括图表反映的变化趋势。", "答案：持续增长。", "解析：读图。",
        "13. 分析推动增长的主要原因。", "答案：创新驱动。", "解析：材料。",
        "14. 提出一条可持续发展建议。", "答案：优化营商环境。", "解析：要点。",
        "组结束",
    ])
    doc = parse_paste_text("\n".join(lines), subject_id="zj_social")["draft"]
    doc["meta"].update(id="soc_14_1p", revision=1, version_digest="6" * 64, updated_at="2026-12-20T00:00:00Z")
    pdf_out = render_locked_document(
        doc,
        audience="student",
        fmt="pdf",
        preset="a4_1",
        show_binding_line=False,
        compact=True,
        image_resolver=lambda blk: store.get_asset(blk["asset_id"]),
    )
    pages = len(PdfReader(io.BytesIO(pdf_out.content)).pages)
    assert pages in (1, 2), f"expected honest 1-2 pages with writable floor, got {pages}"


# ---------------------------------------------------------------------------
# P1-03: Multi-part physics calculation question keeps stem+(1)+(2)+解 together
# ---------------------------------------------------------------------------

def test_p1_03_physics_multipart_breakable_false(tmp_path: Path):
    raw = (
        "标题：高中物理综合计算\n"
        "大题：一、计算题 | 计算题 | 14\n"
        "1. 质量为 2kg 的物体静止在水平面上，受到 10N 的水平拉力作用，动摩擦因数为 0.2。（1）求加速度；（2）求 3s 末的速度。\n"
        "答案：3 m/s^2 | 9 m/s\n"
        "解析：牛顿第二定律。\n"
    )
    doc = parse_paste_text(raw, subject_id="physics")["draft"]
    # Simulate structured subparts so word/typst emit TOSPart + TOSWorking blocks
    q = doc["sections"][0]["groups"][0]["questions"][0]
    q["subparts"] = [
        {"id": "part_1", "stem": "求加速度；", "points_value": 7, "media": [], "answers": ["3 m/s^2"]},
        {"id": "part_2", "stem": "求 3s 末的速度。", "points_value": 7, "media": [], "answers": ["9 m/s"]},
    ]
    doc["meta"].update(id="phys_q4", revision=1, version_digest="7" * 64, updated_at="2026-12-20T00:00:00Z")
    mat = to_material(doc, audience="student")
    docx_bytes = render_word_bytes(mat, "student")
    edition = read_edition(docx_bytes, tmp_path / "assets", "高中物理综合计算")
    compiled = ASTToTypstCompiler().compile(edition.ast, RenderProfile(mode="student_exam", paper="a4", columns=1))
    # Stem + both subparts + 解： must reside inside ONE breakable: false block
    blocks = compiled.typst_code.split("#block(width: 100%, breakable: false)[")
    matched = [b for b in blocks[1:] if "求加速度" in b and "3s 末的速度" in b and "解" in b]
    assert matched, f"Expected single breakable: false block holding (1), (2), and 解：\n{compiled.typst_code}"


# ---------------------------------------------------------------------------
# P2-04: Bare undelimited LaTeX commands auto-wrapped -> 0 raw \cos/\sin/\theta
# ---------------------------------------------------------------------------

def test_p2_04_bare_latex_auto_wrapped_in_docx_and_pdf():
    phys = print_profile("physics")
    wrapped = _native(r"mg\cos\theta; mg\sin\theta; 向上; mg\cos\theta", phys)
    assert r"$mg\cos\theta$" in wrapped
    assert r"$mg\sin\theta$" in wrapped

    raw = (
        "标题：物理填空公式测试\n"
        "大题：一、填空题 | 填空题 | 4\n"
        "1. 倾角为 θ 的斜面上静止一质量为 m 的物体，支持力、下滑分力、静摩擦力方向、最大静摩擦力近似值分别为____、____、____、____。\n"
        "答案：mg\\cos\\theta | mg\\sin\\theta | 向上 | mg\\cos\\theta\n"
        "解析：正交分解得 mg\\cos\\theta 与 mg\\sin\\theta。\n"
    )
    doc = parse_paste_text(raw, subject_id="physics")["draft"]
    doc["meta"].update(id="bare_tex", revision=1, version_digest="8" * 64, updated_at="2026-12-20T00:00:00Z")

    t_docx = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
    t_pdf = render_locked_document(doc, audience="teacher", fmt="pdf", preset="a4_1", show_binding_line=False)
    xml = _docx_xml(t_docx.content)
    ptxt = _pdf_text(t_pdf.content)
    for bad in (r"\cos", r"\sin", r"\theta"):
        assert bad not in xml, f"Raw {bad} leaked into DOCX XML"
        assert bad not in ptxt, f"Raw {bad} leaked into PDF text"


# ---------------------------------------------------------------------------
# P2-07: Modern Chinese reading skips numbering trailing （有删改） endnote
# ---------------------------------------------------------------------------

def test_p2_07_reading_endnote_not_numbered():
    paras = [f"这是第{i}个自然段的正文内容。" for i in range(1, 9)]
    paras.append("（有删改）")
    raw = (
        "标题：高中语文现代文测试\n"
        "大题：一、现代文阅读 | 阅读理解 | 10\n"
        "材料：\n"
        + "\n".join(paras)
        + "\n材料结束\n"
        "1. 概括文章主旨。\n答案：主题鲜明。\n解析：原文。\n组结束\n"
    )
    doc = parse_paste_text(raw, subject_id="chinese")["draft"]
    doc["meta"].update(id="endnote_test", revision=1, version_digest="9" * 64, updated_at="2026-12-20T00:00:00Z")
    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    txt = _pdf_text(pdf_out.content)
    assert "⑧" in txt
    assert "⑨" not in txt
    assert "有删改" in txt


# ---------------------------------------------------------------------------
# P2-02: Independent 4-option MCQs are balanced (no all-B B,B,B,B runs)
# ---------------------------------------------------------------------------

def test_p2_02_balance_choices_eliminates_all_b():
    payload = {
        "title": "社会选择题测试",
        "target": {"count": 4, "points": 12},
        "sections": [
            {
                "name": "选择题",
                "type": "choice",
                "points": 3,
                "questions": [
                    {
                        "stem": f"独立单选题第{i}题？",
                        "options": [f"干扰项甲{i}", f"正确项乙{i}", f"干扰项丙{i}", f"干扰项丁{i}"],
                        "answer": "B",
                        "explanation": "故选 B。",
                    }
                    for i in range(1, 5)
                ],
            }
        ],
    }
    out = unpack(json.dumps(payload, ensure_ascii=False))
    doc = parse_paste_text(out["text"], subject_id="zj_social")["draft"]
    answers = [q["answers"][0] for s in doc["sections"] for g in s["groups"] for q in g["questions"]]
    assert len(answers) == 4
    assert len(set(answers)) >= 2, f"Expected balanced answers, got {answers}"


# ---------------------------------------------------------------------------
# P1-02, P1-04, P1-05: Prompt hygiene & soft checks
# ---------------------------------------------------------------------------

def test_p1_02_04_05_prompts_and_soft_checks():
    # P1-02: SYSTEM should NOT prime 市舶务/市舶司 and MUST state max 1 occurrence rule
    assert "市舶务" not in SYSTEM and "市舶司" not in SYSTEM
    assert "最多只允许出现在 1 道题中" in SYSTEM

    # P1-04: unquoted frequency assertion triggers non-blocking soft warning
    unquoted_doc = parse_paste_text(
        "标题：语文阅读伪频次\n"
        "大题：一、现代文阅读 | 阅读理解 | 10\n"
        "材料：\n奶奶常在院子里等我放学。\n\n傍晚的风吹过槐树。\n材料结束\n"
        "1. 文章多次写到奶奶在槐树下等“我”的场景，有何作用？\n答案：体现亲情。\n解析：原文。\n组结束\n",
        subject_id="chinese",
    )["draft"]
    u_warns = [w for w in check_paper(unquoted_doc)["warnings"] if w["code"] == "reading_frequency_mismatch"]
    assert len(u_warns) == 1

    # P1-05: essay topic overlapping reading title/ending triggers non-blocking warning
    overlap_doc = parse_paste_text(
        "标题：高一语文综合\n"
        "大题：一、现代文阅读 | 阅读理解 | 10\n"
        "材料：\n老屋的根\n\n老屋的根深深扎在故乡的泥土里。\n材料结束\n"
        "1. 请分析文章标题“根”的含义。\n答案：文化与亲情传承。\n解析：原文。\n组结束\n"
        "大题：二、写作 | 书面表达 | 60\n"
        "2. 请以“根”为话题，写一篇不少于800字的作文。\n答案：范文。\n解析：评分。\n",
        subject_id="chinese",
    )["draft"]
    o_warns = [w for w in check_paper(overlap_doc)["warnings"] if w["code"] == "essay_reading_theme_overlap"]
    assert len(o_warns) == 1 and "根" in o_warns[0]["message"]
