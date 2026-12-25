"""M3 P2-2 & P2-3 regressions: reading label dedup and compact natural student pagination."""
from __future__ import annotations

import io
from docx import Document
from pypdf import PdfReader

from backend.print_rules import print_profile, section_break
from backend.render_pdf import render_locked_document
from backend.render_word import _strip_leading_passage_label, render_word_bytes
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


def test_p2_2_reading_passage_dedups_leading_same_letter_label():
    # Direct helper checks
    assert _strip_leading_passage_label("A\nWelcome to the library.", "A") == "Welcome to the library."
    assert _strip_leading_passage_label("Passage B\nLast Saturday...", "B") == "Last Saturday..."
    assert _strip_leading_passage_label("(C)\nDo you like sports?", "C") == "Do you like sports?"
    assert _strip_leading_passage_label("D篇\nRobots are popular.", "D") == "Robots are popular."
    # Must NOT strip non-matching letters or real sentences starting with 'A'
    assert _strip_leading_passage_label("A friend in need.", "A") == "A friend in need."
    assert _strip_leading_passage_label("B\nWrong label.", "A") == "B\nWrong label."

    raw = (
        "标题：英语阅读去重回归\n"
        "大题：阅读理解 | 选择题 | 2\n"
        "说明：阅读下面短文，选出最佳选项。\n"
        "材料：\n"
        "A\n"
        "Welcome to the City Library! It opens at 10:00 a.m.\n"
        "材料结束\n"
        "1. When does it open?\n"
        "A. 9:00\nB. 10:00\nC. 11:00\nD. 12:00\n"
        "答案：B\n解析：原文。\n"
        "组结束\n"
        "材料：\n"
        "Passage B\n"
        "Last Saturday, Li Ming climbed a mountain with Tom.\n"
        "材料结束\n"
        "2. Who went with Li Ming?\n"
        "A. Jack\nB. Tom\nC. Lily\nD. Amy\n"
        "答案：B\n解析：原文。\n"
        "组结束\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    mat = to_material(doc, audience="student")
    docx_bytes = render_word_bytes(mat, "student")
    parsed = Document(io.BytesIO(docx_bytes))

    article_texts = [p.text.strip() for p in parsed.paragraphs if getattr(p.style, "style_id", "") == "TOSArticle"]
    passage_texts = [p.text.strip() for p in parsed.paragraphs if getattr(p.style, "style_id", "") == "TOSPassage"]
    assert article_texts == ["A", "B"]
    assert all(t not in ("A", "B", "Passage B") for t in passage_texts)
    assert any("Welcome to the City Library" in t for t in passage_texts)
    assert any("Last Saturday, Li Ming climbed" in t for t in passage_texts)


def test_p2_3_cloze_and_multi_passage_reading_flow_naturally_without_orphan_page():
    eng = print_profile("english")
    # Cloze must not force a hard page break after task reading
    assert not section_break("cloze", {"stem": "(21)____"}, eng, True)
    # Long essay writing (>=10 lines) still gets its own page break
    assert section_break("writing", {"stem": "Write about 100 words."}, eng, True)

    # Multi-passage reading + task reading + cloze flows compactly without an isolated sparse page
    parts = [
        "标题：英语分页紧凑化回归",
        "大题：阅读理解 | 选择题 | 2",
        "说明：阅读下面短文，选出最佳选项。",
    ]
    qno = 1
    for idx, letter in enumerate("ABCD"):
        parts.extend([
            "材料：",
            letter,
            f"Passage {letter} paragraph one introduces a lively middle school story about daily learning, friendship, and hobbies. " * 4,
            f"Passage {letter} paragraph two describes how students work together after school to solve simple problems happily. " * 3,
            "材料结束",
        ])
        for _ in range(3 if idx == 0 else 4):
            parts.extend([
                f"{qno}. Sample reading question {qno} about passage {letter}?",
                "A. First choice", "B. Second choice", "C. Third choice", "D. Fourth choice",
                "答案：A", "解析：原文依据。",
            ])
            qno += 1
        parts.append("组结束")
    parts.extend([
        "大题：任务型阅读 | 填空 | 2",
        "说明：从A-E中选出四项，最后一题回答问题。",
        "材料：",
        "How to study well\n(16)____ Listen carefully in class.\n(17)____ Take clear notes.\n(18)____ Review every evening.\n(19)____ Ask teachers for help.\n\nA. Ask questions.\nB. Listen well.\nC. Write notes.\nD. Review often.\nE. Play games.",
        "材料结束",
        "16. (16)____\n答案：B\n解析：略。",
        "17. (17)____\n答案：C\n解析：略。",
        "18. (18)____\n答案：D\n解析：略。",
        "19. (19)____\n答案：A\n解析：略。",
        "20. What helps you study well? (不超过15个词)\n答案：Listening carefully and reviewing often.\n解析：略。",
        "组结束",
        "大题：完形填空 | 完形填空 | 1",
        "说明：选择最佳选项。",
        "材料：",
        " ".join(f"Word ({i})____ here." for i in range(21, 31)),
        "材料结束",
    ])
    for i in range(21, 31):
        parts.extend([f"{i}. ({i})____", "A. one", "B. two", "C. three", "D. four", "答案：A", "解析：略。"])
    parts.append("组结束")

    doc = parse_paste_text("\n".join(parts), subject_id="english")["draft"]
    doc["meta"].update(id="m3_compact_flow", revision=1, version_digest="c" * 64, updated_at="2026-12-25T00:00:00Z")
    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    reader = PdfReader(io.BytesIO(pdf_out.content))
    page_texts = [(p.extract_text() or "").strip() for p in reader.pages]
    # No near-blank orphan page (<150 chars) anywhere in the middle of the paper
    for idx, txt in enumerate(page_texts[:-1], 1):
        assert len(txt) >= 150, f"Page {idx} is an unexpectedly sparse orphan page ({len(txt)} chars): {txt!r}"


def test_word_bank_renders_bordered_box_in_docx_and_pdf():
    raw = (
        "标题：选词填空方框回归测试\n"
        "大题：词汇运用（A. 选词填空） | 填空 | 1\n"
        "说明：用方框中所给单词的适当形式填空。\n"
        "材料：\n"
        "备选词：help | busy | friend | early | play\n\n"
        "I have a good (1)____ called Eric. He often (2)____ others.\n"
        "材料结束\n"
        "1. (1)____\n答案：friend\n解析：名词。\n"
        "2. (2)____\n答案：helps\n解析：三单。\n"
        "组结束\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    doc["meta"].update(id="m4_wb_box", revision=1, version_digest="w" * 64, updated_at="2026-12-25T00:00:00Z")
    mat = to_material(doc, audience="student")
    docx_bytes = render_word_bytes(mat, "student")
    parsed = Document(io.BytesIO(docx_bytes))

    wb_tables = [t for t in parsed.tables if getattr(t.style, "style_id", "") == "TOSWordBank"]
    assert len(wb_tables) == 1
    assert len(wb_tables[0].rows) == 1 and len(wb_tables[0].columns) == 1
    cell_text = wb_tables[0].cell(0, 0).text
    assert "备选词：" in cell_text and "help" in cell_text and "friend" in cell_text
    tbl_xml = wb_tables[0]._tbl.xml
    assert "w:tblBorders" in tbl_xml
    for side in ("w:top", "w:left", "w:bottom", "w:right"):
        assert side in tbl_xml

    # Also verify PDF bridge keeps the bordered block in Typst compilation & compiles cleanly
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from backend.word_edition import read_edition
    from tutoros_typst.ast import RenderProfile
    from tutoros_typst.compiler.ast_compiler import ASTToTypstCompiler

    with TemporaryDirectory() as tmpdir:
        edition = read_edition(docx_bytes, Path(tmpdir), "选词填空方框回归测试")
        compiled = ASTToTypstCompiler.compile(edition.ast, RenderProfile(mode="student_exam", paper="a4", columns=1))
        assert "stroke: 0.55pt" in compiled.typst_code
        assert "备选词：" in compiled.typst_code

    pdf_out = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    reader = PdfReader(io.BytesIO(pdf_out.content))
    assert len(reader.pages) == 1
    pdf_text = reader.pages[0].extract_text() or ""
    assert "备选词：" in pdf_text and "friend" in pdf_text

