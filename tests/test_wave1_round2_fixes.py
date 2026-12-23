"""Round 2 targeted regression tests (P0-01, P1-04/05/06/08/09/10/11/12, P2-01/05/06/07/08)."""
from __future__ import annotations

import io
import json
import zipfile
from decimal import Decimal
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from backend.diagrams import (
    STUDENT_ONLY_IMG_PREFIX,
    TEACHER_ONLY_IMG_PREFIX,
    build_split_diagram_specs,
    render_diagram,
)
from backend.docx_helpers import _stem_blocks
from backend.draft_check import check_paper
from backend.render_pdf import render_locked_document
from backend.render_word import _split_teacher_essay_lines, _teacher_text, render_word_bytes
from backend.store import PaperStore
from backend.structured import SYSTEM, _loads_json_tolerant, unpack
from backend.text_parser import parse_paste_text
from backend.to_material import _parse_explicit_rubric_points, extract_explicit_line_score, to_material
from backend.word_edition import read_edition
from tutoros_typst.ast import RenderProfile
from tutoros_typst.compiler.ast_compiler import ASTToTypstCompiler


def _pdf_text(raw: bytes) -> str:
    r = PdfReader(io.BytesIO(raw))
    return "\n".join(p.extract_text() or "" for p in r.pages)


def _docx_xml(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        return zf.read("word/document.xml").decode("utf-8", errors="ignore")


# ---------------------------------------------------------------------------
# P0-01: Tolerant JSON recovery for unescaped English quotes
# ---------------------------------------------------------------------------

def test_p0_01_tolerant_json_recovery_real_and_synthetic():
    synthetic = (
        '{\n'
        '  "title": "Grade 8 English",\n'
        '  "target": {"count": 1, "points": 5, "minutes": 10},\n'
        '  "sections": [{\n'
        '    "name": "Reading",\n'
        '    "type": "reading",\n'
        '    "points": 5,\n'
        '    "passage": "Last Friday, our school held a "Green Day". Amy said, "I never knew planting flowers could be so much fun."\\n\\nAfter school I walked home.",\n'
        '    "questions": [{\n'
        '      "stem": "What did Amy think of planting flowers?",\n'
        '      "options": ["Boring", "Fun", "Hard", "Easy"],\n'
        '      "answer": "B",\n'
        '      "explanation": "Amy said it was fun.",\n'
        '    }],\n'
        '  }]\n'
        '}'
    )
    res = unpack(synthetic)
    assert res.get("needs_review") is not True
    doc = parse_paste_text(res["text"], subject_id="english")["draft"]
    assert sum(len(g["questions"]) for s in doc["sections"] for g in s["groups"]) == 1
    assert "Green Day" in doc["sections"][0]["groups"][0]["passage_body"]
    assert "I never knew planting flowers" in doc["sections"][0]["groups"][0]["passage_body"]

    # Real audit samples (read-only; use Path.home() so no hardcoded absolute user path lives in tests)
    audit_dir = Path.home() / "Documents" / "ChatGPT" / "TutorOS-Paper-Audit" / "route_a_20261220" / "round1" / "json"
    samples = [
        audit_dir / "02_初中八年级英语_语篇填空与阅读_attempt1_p0_crash_initial_gen.json",
        audit_dir / "02_初中八年级英语_语篇填空与阅读_initial_gen.json",
    ]
    for sample_path in samples:
        if sample_path.is_file():
            payload = json.loads(sample_path.read_text(encoding="utf-8"))
            bad_text = payload["gen"]["text"]
            parsed_obj = _loads_json_tolerant(bad_text)
            assert isinstance(parsed_obj.get("sections"), list)
            out = unpack(bad_text, raw_requirement=payload.get("prompt", ""))
            assert out.get("needs_review") is not True, f"Failed to recover {sample_path.name}"
            parsed_doc = parse_paste_text(out["text"], subject_id="english")["draft"]
            q_cnt = sum(len(g["questions"]) for s in parsed_doc["sections"] for g in s["groups"])
            assert q_cnt >= 14, f"Expected >=14 recovered questions in {sample_path.name}, got {q_cnt}"


# ---------------------------------------------------------------------------
# P1-11 & P2-06: Empty forces fallback + abstract theta label
# ---------------------------------------------------------------------------

def test_p1_11_and_p2_06_empty_forces_and_abstract_theta(tmp_path: Path):
    assert "forces 数组" in SYSTEM
    assert "严禁留空" in SYSTEM

    empty_incline = {"kind": "force_diagram", "scene": "incline", "angle": 30, "forces": []}
    s_spec, t_spec, notes = build_split_diagram_specs(
        empty_incline,
        stem="倾角为 θ 的粗糙斜面上静止一木块，请画出受力分析图。",
        answers=["受 G、N、f 三个力"],
    )
    assert s_spec is not None and s_spec["show_forces"] is False
    assert t_spec is not None and t_spec["show_forces"] is True
    assert [f["label"] for f in t_spec["forces"]] == ["G", "N", "f"]
    assert s_spec.get("angle_label") == "θ"
    assert t_spec.get("angle_label") == "θ"
    assert any("自动补全" in n for n in notes)

    s_png = render_diagram(s_spec, alt="student")
    t_png = render_diagram(t_spec, alt="teacher")
    assert s_png != t_png

    # Smooth incline omits friction f
    _, t_smooth, _ = build_split_diagram_specs(
        {"kind": "force_diagram", "scene": "incline", "forces": []},
        stem="倾角为 30° 的光滑斜面上有一物块下滑。",
    )
    assert [f["label"] for f in t_smooth["forces"]] == ["G", "N"]
    assert "angle_label" not in t_smooth

    # End-to-end unpack produces both student & teacher images
    store = PaperStore(tmp_path / "store")
    raw_json = json.dumps(
        {
            "title": "高中物理牛顿力学练习",
            "target": {"count": 1, "points": 8},
            "sections": [
                {
                    "name": "解答题",
                    "type": "solution",
                    "points": 8,
                    "questions": [
                        {
                            "stem": "倾角为 θ 的粗糙斜面上静止一物块，画出受力图。",
                            "answer": "受 G、N、f。",
                            "explanation": "三力平衡。",
                            "diagram": empty_incline,
                        }
                    ],
                }
            ],
        },
        ensure_ascii=False,
    )
    out = unpack(raw_json, save_asset=store.save_asset)
    assert STUDENT_ONLY_IMG_PREFIX in out["text"]
    assert TEACHER_ONLY_IMG_PREFIX in out["text"]


# ---------------------------------------------------------------------------
# P1-12: Reject pure question-type titles like "选择题"
# ---------------------------------------------------------------------------

def test_p1_12_title_type_only_guard():
    bad = json.dumps(
        {
            "title": "选择题",
            "target": {"count": 1, "points": 4},
            "sections": [
                {
                    "name": "选择题",
                    "type": "choice",
                    "points": 4,
                    "questions": [
                        {"stem": "牛顿第一定律说明？", "options": ["惯性", "力是维持运动的原因", "无", "略"], "answer": "A", "explanation": "惯性。"}
                    ],
                }
            ],
        },
        ensure_ascii=False,
    )
    out = unpack(bad, raw_requirement="高中物理牛顿力学练习")
    first_line = out["text"].splitlines()[0]
    assert first_line != "标题：选择题"
    assert "高中物理" in first_line


# ---------------------------------------------------------------------------
# P1-05: Headerless pipe table rendered as real table in DOCX & PDF
# ---------------------------------------------------------------------------

def test_p1_05_headerless_pipe_table_docx_and_pdf():
    md = "年份 | 产值(亿元) | 增速(%)\n2021 | 6200 | 7.1\n2022 | 6900 | 6.8"
    blocks = list(_stem_blocks(md))
    assert len(blocks) == 1 and isinstance(blocks[0], tuple)
    assert blocks[0][0] == ["年份", "产值(亿元)", "增速(%)"]
    assert len(blocks[0][1]) == 2

    raw = (
        "标题：社会统计表测试\n"
        "大题：一、材料题 | 简答题 | 10\n"
        "材料：\n"
        "年份 | 指标A | 指标B\n"
        "2022 | 120 | 35%\n"
        "2023 | 150 | 42%\n"
        "材料结束\n"
        "1. 根据表格概括变化趋势。\n答案：逐年上升。\n解析：读表。\n组结束\n"
    )
    doc = parse_paste_text(raw, subject_id="zj_social")["draft"]
    doc["meta"].update(id="tbl_no_sep", revision=1, version_digest="c" * 64, updated_at="2026-12-20T00:00:00Z")

    docx_out = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False)
    wdoc = Document(io.BytesIO(docx_out.content))
    assert len(wdoc.tables) == 1
    assert len(wdoc.tables[0].rows) == 3

    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    p_text = _pdf_text(pdf_out.content)
    assert "|" not in p_text
    assert "指标A" in p_text.replace(" ", "") and "150" in p_text


# ---------------------------------------------------------------------------
# P1-06: Compact mode genuinely shrinks 15-question social paper to 1 page
# ---------------------------------------------------------------------------

def test_p1_06_social_compact_fits_single_page(tmp_path: Path):
    store = PaperStore(tmp_path / "store")
    bar_bytes = render_diagram({"kind": "bar", "labels": ["2021", "2022", "2023"], "values": [62, 69, 76], "y_label": "指数"})
    bar_aid = store.save_asset(bar_bytes)

    lines = [
        "标题：九年级社会综合测验（45分钟）",
        "大题：一、判断题 | 判断题 | 2",
    ]
    for i in range(1, 7):
        lines.extend([f"{i}. 陈述条目{i}表述基本正确。", "答案：正确", "解析：要点。"])
    lines.append("大题：二、选择题 | 选择题 | 3")
    for i in range(7, 13):
        lines.extend([f"{i}. 社会常识选择题{i}？", "A. 选项甲", "B. 选项乙", "C. 选项丙", "D. 选项丁", "答案：A", "解析：要点。"])
    lines.extend([
        "大题：三、材料分析 | 简答题 | 6",
        "材料：",
        "下表为某地经济模拟数据：",
        "年份 | 增加值 | 占比",
        "2022 | 6900 | 70.8%",
        "2023 | 7600 | 71.5%",
        "材料结束",
        f"图：{bar_aid} | 模拟统计图",
        "13. 概括图表反映的变化趋势。",
        "答案：持续增长。",
        "解析：读图。",
        "14. 分析上述变化的主要原因。",
        "答案：创新驱动。",
        "解析：结合材料。",
        "15. 提出一条发展建议。",
        "答案：优化营商环境。",
        "解析：言之有理。",
        "组结束",
    ])
    doc = parse_paste_text("\n".join(lines), subject_id="zj_social")["draft"]
    doc["meta"].update(id="soc_compact", revision=1, version_digest="d" * 64, updated_at="2026-12-20T00:00:00Z")

    pdf_compact = render_locked_document(
        doc,
        audience="student",
        fmt="pdf",
        preset="a4_1",
        show_binding_line=False,
        compact=True,
        image_resolver=lambda blk: store.get_asset(blk["asset_id"]),
    )
    pages = len(PdfReader(io.BytesIO(pdf_compact.content)).pages)
    assert pages == 1, f"Expected compact 15-q social paper on 1 page, got {pages} pages"


# ---------------------------------------------------------------------------
# P1-08: Image-bearing question keeps stem + diagram + working intact
# ---------------------------------------------------------------------------

def test_p1_08_stem_with_image_wrapped_breakable_false(tmp_path: Path):
    store = PaperStore(tmp_path / "store")
    tri_aid = store.save_asset(
        render_diagram({"kind": "triangle", "points": [[0, 3], [0, 0], [4, 0]], "labels": ["A", "B", "C"], "right_angles": ["ABC"]})
    )
    raw = (
        "标题：数学几何测试\n"
        "大题：一、解答题 | 解答题 | 10\n"
        "1. 如图，在直角三角形 ABC 中，求斜边长。\n"
        f"图：{tri_aid} | 直角三角形ABC\n"
        "答案：5\n解析：勾股定理。\n"
    )
    doc = parse_paste_text(raw, subject_id="math")["draft"]
    doc["meta"].update(id="img_keep", revision=1, version_digest="e" * 64, updated_at="2026-12-20T00:00:00Z")
    mat = to_material(doc, audience="student")
    docx_bytes = render_word_bytes(mat, "student", image_resolver=lambda blk: store.get_asset(blk["asset_id"]))

    edition = read_edition(docx_bytes, tmp_path / "assets", "数学几何测试")
    compiled = ASTToTypstCompiler().compile(edition.ast, RenderProfile(mode="student_exam", paper="a4", columns=1))
    assert "breakable: false" in compiled.typst_code
    assert "inline-media" in compiled.typst_code

    wdoc = Document(io.BytesIO(docx_bytes))
    stem_ps = [p for p in wdoc.paragraphs if "直角三角形 ABC" in p.text]
    assert stem_ps and stem_ps[0].paragraph_format.keep_with_next is True


# ---------------------------------------------------------------------------
# P1-09: Compound rubric parsing & no fake auto-even left column
# ---------------------------------------------------------------------------

def test_p1_09_compound_rubric_parsing_and_bullet_fallback():
    assert extract_explicit_line_score("第（1）问6分：写对公式（2分），代入（2分），结果（2分）") == Decimal("6")
    assert extract_explicit_line_score("关键要点（各1分，共3分）") == Decimal("3")
    pts = _parse_explicit_rubric_points(
        ["第（1）问6分：列式正确得3分，结果3分", "第（2）问6分：关键要点（各2分，共6分）"],
        Decimal("12"),
    )
    assert pts == [6, 6]

    raw_ok = (
        "标题：数学大题\n"
        "大题：一、解答题 | 解答题 | 12\n"
        "1. 完成下列两问。\n"
        "答案：略\n"
        "解析：步骤清晰。\n"
        "评分：第（1）问6分：写对公式（各2分，共6分）；第（2）问6分：结论正确（6分）\n"
    )
    doc_ok = parse_paste_text(raw_ok, subject_id="math")["draft"]
    rep = check_paper(doc_ok)
    assert not any(w["code"] == "rubric_score_mismatch" for w in rep["warnings"])

    raw_bad = (
        "标题：数学大题冲突测试\n"
        "大题：一、解答题 | 解答题 | 12\n"
        "1. 完成解答。\n"
        "答案：略\n"
        "解析：步骤。\n"
        "评分：步骤一（各1分，共3分）；步骤二（5分）\n"
    )
    doc_bad = parse_paste_text(raw_bad, subject_id="math")["draft"]
    mat = to_material(doc_bad, audience="teacher")
    rub = mat["math_items"][0]["payload"]["rubric"]
    assert rub.get("hide_auto_points") is True
    docx_t = render_word_bytes(mat, "teacher")
    assert "•" in _docx_xml(docx_t)


# ---------------------------------------------------------------------------
# P2-01, P2-05, P2-07, P2-08, P1-04, P1-10
# ---------------------------------------------------------------------------

def test_p2_and_semantic_soft_checks():
    # P2-07: strip leaked `rubric` field name
    assert "rubric" not in _teacher_text("评分要点见 rubric。").lower()
    assert "rubric" not in _teacher_text("详见（rubric）").lower()

    # P2-01: Chinese essay title;body split onto separate lines
    assert _split_teacher_essay_lines("成长的印记；那是一个微雨的清晨，我推开家门。") == [
        "成长的印记",
        "那是一个微雨的清晨，我推开家门。",
    ]

    # P2-05: auto-fill minutes when omitted
    raw_no_min = json.dumps(
        {
            "title": "高中物理综合测验",
            "target": {"count": 2, "points": 20, "minutes": None},
            "sections": [
                {
                    "name": "计算题",
                    "type": "calculation",
                    "points": 10,
                    "questions": [
                        {"stem": "求速度。", "answer": "5 m/s", "explanation": "公式。"},
                        {"stem": "求加速度。", "answer": "2 m/s^2", "explanation": "公式。"},
                    ],
                }
            ],
        },
        ensure_ascii=False,
    )
    out = unpack(raw_no_min)
    assert isinstance(out.get("minutes"), int) and out["minutes"] >= 15

    # P2-08: explicit 40x20 = 800 cell grid includes trailing 800字 marker in DOCX & PDF
    doc_800 = parse_paste_text(
        "标题：八百字作文格\n大题：作文 | 书面表达 | 60\n1. 写一篇不少于800字的文章。\n答案：范文。\n解析：评分。\n",
        subject_id="chinese",
    )["draft"]
    doc_800["sections"][0]["groups"][0]["questions"][0]["answer_lines"] = None
    doc_800["meta"].update(id="grid800", revision=1, version_digest="1" * 64, updated_at="2026-12-20T00:00:00Z")
    mat_800 = to_material(doc_800, audience="student")
    mat_800["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["answer_area"] = {"kind": "essay_grid", "lines": 40}
    docx_800 = render_word_bytes(mat_800, "student")
    for mark in ("200字", "400字", "600字", "800字"):
        assert mark in _docx_xml(docx_800).replace(" ", "")

    # P1-04 & P1-10: soft warnings for cross-question proper noun leak & light-rope conflict
    leak_doc = parse_paste_text(
        "标题：社会与物理软检\n"
        "大题：一、判断题 | 判断题 | 2\n"
        "1. 南宋时期在温州设立市舶务管理对外贸易。\n答案：正确\n解析：史实。\n"
        "大题：二、材料题 | 简答题 | 4\n"
        "2. 写出南宋管理海外贸易的机构名称。\n答案：市舶务\n解析：史实。\n",
        subject_id="zj_social",
    )["draft"]
    leak_warns = [w for w in check_paper(leak_doc)["warnings"] if w["code"] == "cross_question_leak"]
    assert len(leak_warns) >= 1 and "市舶务" in leak_warns[0]["message"]

    rope_doc = parse_paste_text(
        "标题：物理连接体\n"
        "大题：一、计算题 | 计算题 | 8\n"
        "1. 物体 A 在右、B 在左，用轻绳相连，用水平力向左拉 A 使两者一起向左运动。\n答案：无解\n解析：轻绳只能拉不能推。\n",
        subject_id="physics",
    )["draft"]
    rope_warns = [w for w in check_paper(rope_doc)["warnings"] if w["code"] == "physics_rope_direction"]
    assert len(rope_warns) == 1
