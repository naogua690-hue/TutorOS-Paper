"""Regression tests for Wave 2 fixes: requirements pin, chemistry scripts, negative line charts,
English grammar inline blanks with clues, and bracketed fullwidth-space pseudo-table guards.
"""
from __future__ import annotations

import io
from pathlib import Path

from docx import Document
from pypdf import PdfReader
import pytest

from backend.diagrams import inspect_diagram_image
from backend.docx_helpers import _stem_blocks
from backend.text_parser import parse_paste_text
from backend.render_pdf import render_locked_document
from backend.render_word import _is_passage_inline_blank_only
from backend.subject_diagrams import render as render_diagram
from backend.word_rich import _normalize_isolated_scripts
from tutoros_typst.compiler.escaper import compile_math


def test_requirements_tex2typst_resolvable_pin():
    text = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8")
    assert "tex2typst>=0.3.0" not in text
    assert "tex2typst>=0.1.7" in text


def test_chemistry_isolated_scripts_and_arrows_no_bare_latex():
    assert _normalize_isolated_scripts("高锰酸钾（KMnO$_4$）") == r"高锰酸钾（$\mathrm{KMnO}_4$）"
    assert _normalize_isolated_scripts("C$_2$H$_5$OH + 3O$_2$") == r"$\mathrm{C}_2\mathrm{H}_5\mathrm{OH}$ + 3$\mathrm{O}_2$"
    assert _normalize_isolated_scripts("CO$_2\\uparrow$") == r"$\mathrm{CO}_2\uparrow$"
    assert _normalize_isolated_scripts("Cu(OH)$_2\\downarrow$") == r"$\mathrm{Cu(OH)}_2\downarrow$"

    for arrow_expr in (
        r"\xrightarrow{\ \text{点燃}\ }",
        r"\xrightarrow{\ \text{MnO}_2\ }",
        r"\xrightarrow{\ \Delta\ }",
    ):
        warnings: list[str] = []
        out = compile_math(arrow_expr, "latex", warnings=warnings)
        assert not out.startswith("#raw("), f"Unexpected raw fallback for {arrow_expr}: {out}"
        assert "arrow.r" in out
        assert not warnings

    raw = (
        "标题：九年级化学测试卷\n"
        "大题：选择题 | 选择题 | 3\n"
        "1. 乙醇（C$_2$H$_5$OH）燃烧：C$_2$H$_5$OH + 3O$_2$ $\\xrightarrow{\\ \\text{点燃}\\ }$ 2CO$_2$ + 3X，高锰酸钾（KMnO$_4$）\n"
        "A. H$_2$\nB. H$_2$O$_2$\nC. H$_2$O\nD. CH$_4$\n"
        "答案：C\n"
        "解析：反应生成 CO$_2\\uparrow$ 与 Cu(OH)$_2\\downarrow$，质量 4.4 \\mathrm{g}。\n"
        "大题：化学方程式 | 填空题 | 4\n"
        "2. 过氧化氢分解制取氧气\n"
        "答案：2H$_2$O$_2$ $\\xrightarrow{\\ \\text{MnO}_2\\ }$ 2H$_2$O + O$_2\\uparrow$\n"
        "解析：2KMnO$_4$ $\\xrightarrow{\\ \\Delta\\ }$ K$_2$MnO$_4$ + MnO$_2$ + O$_2\\uparrow$。\n"
    )
    doc = parse_paste_text(raw, subject_id="chemistry")["draft"]
    doc["meta"].update(id="w2_chem_test", revision=1, version_digest="a" * 64, updated_at="2026-12-22T00:00:00Z")

    for aud in ("student", "teacher"):
        docx_out = render_locked_document(doc, audience=aud, fmt="word", preset="a4_1", show_binding_line=False)
        wdoc = Document(io.BytesIO(docx_out.content))
        docx_text = "\n".join(
            [p.text for p in wdoc.paragraphs] + [c.text for t in wdoc.tables for r in t.rows for c in r.cells]
        )
        for token in ("$", r"\uparrow", r"\downarrow", r"\xrightarrow", r"\mathrm"):
            assert token not in docx_text, f"Leaked {token!r} in chemistry {aud} DOCX"

        pdf_out = render_locked_document(doc, audience=aud, fmt="pdf", preset="a4_1", show_binding_line=False)
        reader = PdfReader(io.BytesIO(pdf_out.content))
        pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        for token in ("$", r"\uparrow", r"\downarrow", r"\xrightarrow", r"\mathrm"):
            assert token not in pdf_text, f"Leaked {token!r} in chemistry {aud} PDF"


def test_line_chart_allows_negative_values_and_bar_keeps_nonnegative_check():
    spec = {
        "kind": "line",
        "title": "光照强度对净光合速率的影响",
        "x_label": "光照强度(klx)",
        "y_label": "净光合速率",
        "unit": "mg/(100cm²·h)",
        "labels": ["0", "2", "4", "6", "8", "10"],
        "values": [-4.0, -1.5, 2.0, 5.5, 6.0, 6.0],
    }
    png = render_diagram(spec)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    qc = inspect_diagram_image(png)
    assert qc["width"] == 1500
    assert qc["height"] == 900
    assert qc["non_white_ratio"] > 0.01

    with pytest.raises(ValueError):
        render_diagram({"kind": "bar", "labels": ["A", "B"], "values": [-1, 3]})


def test_english_grammar_inline_blank_clues_suppressed_without_losing_teacher_items():
    passage = (
        "Last Saturday, my family went to the park. We (1)____ (take) some food. "
        "My sister (2)____ (be) excited and saw many (3)____ (bird). "
        "We sat (4)____ the lake. Dad taught (5)____ (we) to fly a kite."
    )
    assert _is_passage_inline_blank_only({"stem": "(1) take"}, passage)
    assert _is_passage_inline_blank_only({"stem": "(2) be"}, passage)
    assert _is_passage_inline_blank_only({"stem": "(3) bird"}, passage)
    assert _is_passage_inline_blank_only({"stem": "(4)"}, passage)
    assert _is_passage_inline_blank_only({"stem": "(5) we"}, passage)
    assert not _is_passage_inline_blank_only({"stem": "(1) (go)"})

    raw = (
        "标题：七年级英语语法填空回归\n"
        "大题：完形填空 | 完形填空 | 2\n"
        "说明：选出最佳选项。\n"
        "材料：\n"
        "Every day I (1)____ to school by bike. I (2)____ my friends. We (3)____ football. "
        "I (4)____ lunch at noon. Then I (5)____ home.\n"
        "材料结束\n"
        "1. (1)\nA. go\nB. goes\nC. going\nD. went\n答案：A\n解析：go。\n"
        "2. (2)\nA. meet\nB. meets\nC. met\nD. meeting\n答案：A\n解析：meet。\n"
        "3. (3)\nA. play\nB. plays\nC. played\nD. playing\n答案：A\n解析：play。\n"
        "4. (4)\nA. have\nB. has\nC. had\nD. having\n答案：A\n解析：have。\n"
        "5. (5)\nA. walk\nB. walks\nC. walked\nD. walking\n答案：A\n解析：walk。\n"
        "组结束\n"
        f"大题：语法填空 | 语法填空 | 2\n说明：填空。\n材料：\n{passage}\n材料结束\n"
        "6. (1) take\n答案：took\n解析：过去时。\n"
        "7. (2) be\n答案：was\n解析：过去时。\n"
        "8. (3) bird\n答案：birds\n解析：复数。\n"
        "9. (4)\n答案：by\n解析：介词。\n"
        "10. (5) we\n答案：us\n解析：宾格。\n"
        "组结束\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    doc["meta"].update(id="w2_eng_test", revision=1, version_digest="b" * 64, updated_at="2026-12-22T00:00:00Z")

    s_docx = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False)
    swdoc = Document(io.BytesIO(s_docx.content))
    stext = "\n".join(p.text for p in swdoc.paragraphs)
    for dup in ("6.\xa0(1) take", "7.\xa0(2) be", "8.\xa0(3) bird", "10.\xa0(5) we"):
        assert dup not in stext
    for num in ("(6) ", "(7) ", "(8) ", "(9) ", "(10) "):
        assert num in stext

    t_docx = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
    twdoc = Document(io.BytesIO(t_docx.content))
    ttext = "\n".join(p.text for p in twdoc.paragraphs)
    for expected in ("6.（2 分）took", "7.（2 分）was", "8.（2 分）birds", "9.（2 分）by", "10.（2 分）us"):
        assert expected in ttext


def test_pseudo_table_does_not_split_bracketed_spaces():
    stem = (
        "下面句子中，括号里应填的同音字依次是（　　）\n"
        "（1）小刚把（　）业本放在桌上。\n"
        "（2）我们要爱（　）公物。\n"
        "备选字：作　做　护　户"
    )
    blocks = list(_stem_blocks(stem))
    assert len(blocks) == 1
    assert isinstance(blocks[0], str)

    # Halfwidth spaces inside ASCII parens should also stay intact.
    halfwidth = "Select the best word.\n(1) He went (  ) school at 7.\n(2) She read (  ) books at 8."
    hw_blocks = list(_stem_blocks(halfwidth))
    assert len(hw_blocks) == 1
    assert isinstance(hw_blocks[0], str)

    # Real tab-aligned pseudo tables must still be parsed as tables.
    real_tbl = "年份\t产值(亿元)\t增速(%)\n2021\t6200\t7.1\n2022\t6900\t6.8\n2023\t7600\t7.4"
    tbl_blocks = list(_stem_blocks(real_tbl))
    assert len(tbl_blocks) == 1
    assert isinstance(tbl_blocks[0], tuple)
    assert len(tbl_blocks[0][1]) == 3
