"""Attempt 14 seal patch regression tests:
1. English passage inline-blank placeholder instructions suppressed in student DOCX
   (word_bank, fill, grammar) without losing clues or independent questions.
2. English task_reading shared A-E options deduplicated to render ONCE in student DOCX
   while preserving independent open question Q20 and full teacher answers/explanations.
3. Non-uniform math 120-score paper scoring & P0 Q22 export blocking intact when assets exist.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient

from backend import draft_check, main as main_mod
from backend.render_pdf import render_locked_document
from backend.render_word import _is_passage_inline_blank_only, render_word_bytes
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


def _make_doc(paper_id: str, subject_id: str, raw: str) -> dict:
    doc = parse_paste_text(raw, subject_id=subject_id)["draft"]
    doc["meta"]["id"] = paper_id
    doc["meta"]["subject_id"] = subject_id
    doc["meta"]["print_profile"] = {"preset": "a4_1", "show_binding_line": False}
    return doc


def _all_docx_text(docx_bytes: bytes) -> str:
    doc = Document(io.BytesIO(docx_bytes))
    parts = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    parts.append(p.text)
    return "\n".join(parts)


def test_chinese_inline_blank_placeholder_instructions_suppressed_safely():
    wb_passage = "Word bank: strong, month\nHe wanted to get (36)____ every (37)____."
    fill_passage = "We had to (45)____ (穿过) a bridge in busy (46)____ (交通)."
    gram_passage = "Last Sunday we (51)____ (climb) a hill and checked weather (52)____ TV."

    assert _is_passage_inline_blank_only({"stem": "用方框中所给词的适当形式填空 (36)。"}, wb_passage)
    assert _is_passage_inline_blank_only({"stem": "根据中文提示填写单词 (45)。"}, fill_passage)
    assert _is_passage_inline_blank_only({"stem": "语法填空 (51)。"}, gram_passage)
    assert _is_passage_inline_blank_only({"stem": "语法填空 (52)。"}, gram_passage)
    assert _is_passage_inline_blank_only({"stem": "根据中文提示填写单词 (45) (穿过)。"}, fill_passage)

    # Clue in stem that is NOT in passage must NOT be suppressed
    assert not _is_passage_inline_blank_only({"stem": "根据中文提示填写单词 (45) (游泳)。"}, fill_passage)
    # Real independent questions under a passage must NOT be suppressed
    assert not _is_passage_inline_blank_only(
        {"stem": "What can you do to protect wild animals? (no more than 15 words)"},
        wb_passage,
    )
    assert not _is_passage_inline_blank_only(
        {"stem": "根据短文内容，作者为什么决定每天早起？"},
        wb_passage,
    )
    # Without passage, placeholder instruction is not suppressed
    assert not _is_passage_inline_blank_only({"stem": "语法填空 (51)。"}, "")


def test_english_task_reading_shared_options_once_and_inline_blanks_deduped():
    raw = (
        "标题：八上英语排版收口回归卷\n"
        "大题：任务型阅读 | 任务型阅读 | 2\n"
        "说明：从A-E五个选项中选出四个填入空白处，第5题用不超过15词回答。\n"
        "材料：\n"
        "Wild animals need help.\n"
        "(1)____ Do not buy wild animal products.\n"
        "(2)____ Learn more about them.\n"
        "(3)____ Do not touch hurt animals.\n"
        "(4)____ Tell your friends to join.\n"
        "(5) What can you do to protect wild animals? (no more than 15 words)\n"
        "Options: A. Never buy products. B. Learn more. C. Keep as pets. D. Ask others. E. Be careful.\n"
        "材料结束\n"
        "1. Which sentence can be put in (1)?\n"
        "A. Never buy products.\nB. Learn more.\nC. Keep as pets.\nD. Ask others.\nE. Be careful.\n"
        "答案：A\n解析：对应不买野生动物制品。\n"
        "2. Which sentence can be put in (2)?\n"
        "A. Never buy products.\nB. Learn more.\nC. Keep as pets.\nD. Ask others.\nE. Be careful.\n"
        "答案：B\n解析：对应多了解。\n"
        "3. Which sentence can be put in (3)?\n"
        "A. Never buy products.\nB. Learn more.\nC. Keep as pets.\nD. Ask others.\nE. Be careful.\n"
        "答案：E\n解析：对应小心对待受伤动物。\n"
        "4. Which sentence can be put in (4)?\n"
        "A. Never buy products.\nB. Learn more.\nC. Keep as pets.\nD. Ask others.\nE. Be careful.\n"
        "答案：D\n解析：对应邀请他人加入。\n"
        "5. What can you do to protect wild animals? (no more than 15 words)\n"
        "答案：I can tell my friends to protect wild animals.\n"
        "解析：开放作答，合理且不超过15词即可。\n"
        "组结束\n"
        "大题：词汇运用A选词填空 | 选词填空 | 1\n"
        "说明：用方框中所给词的适当形式填空。\n"
        "材料：\n"
        "Word bank: strong, month, practise\n"
        "Jack wanted to get (6)____ every (7)____.\n"
        "材料结束\n"
        "6. 用方框中所给词的适当形式填空 (6)。\n"
        "答案：stronger\n解析：比较级。\n"
        "7. 用方框中所给词的适当形式填空 (7)。\n"
        "答案：month\n解析：单数名词。\n"
        "组结束\n"
        "大题：词汇运用B单词拼写 | 填空题 | 1\n"
        "说明：根据中文提示写出单词。\n"
        "材料：\n"
        "We had to (8)____ (穿过) a bridge in busy (9)____ (交通).\n"
        "材料结束\n"
        "8. 根据中文提示填写单词 (8)。\n"
        "答案：cross\n解析：动词原形。\n"
        "9. 根据中文提示填写单词 (9)。\n"
        "答案：traffic\n解析：不可数名词。\n"
        "组结束\n"
        "大题：语法填空 | 语法填空 | 1\n"
        "说明：在空白处填入适当的词或括号中所给词的正确形式。\n"
        "材料：\n"
        "Last Sunday we (10)____ (climb) a hill and checked weather (11)____ TV.\n"
        "材料结束\n"
        "10. 语法填空 (10)。\n"
        "答案：climbed\n解析：一般过去时。\n"
        "11. 语法填空 (11)。\n"
        "答案：on\n解析：介词 on TV。\n"
    )
    doc = _make_doc("p14_eng", "english", raw)

    stu_mat = to_material(doc, audience="student")
    stu_bytes = render_word_bytes(stu_mat, "student")
    assert zipfile.ZipFile(io.BytesIO(stu_bytes)).testzip() is None
    stu_text = _all_docx_text(stu_bytes)

    # Task reading: A-E shared options printed ONCE, zero repeated placeholder stems, Q5 kept ONCE
    assert stu_text.count("Never buy products.") == 1
    assert stu_text.count("Learn more.") == 1
    assert stu_text.count("Keep as pets.") == 1
    assert stu_text.count("Ask others.") == 1
    assert stu_text.count("Be careful.") == 1
    assert "Which sentence can be put in" not in stu_text
    assert stu_text.count("What can you do to protect wild animals? (no more than 15 words)") == 1

    # Word bank / fill / grammar placeholder stems suppressed in student paper
    assert "用方框中所给词的适当形式填空 (6)" not in stu_text
    assert "根据中文提示填写单词 (8)" not in stu_text
    assert "语法填空 (10)" not in stu_text

    # Inline blanks in passages are preserved
    assert "(6) __________" in stu_text
    assert "(8) __________ (穿过)" in stu_text
    assert "(10) __________ (climb)" in stu_text

    # Q5 has student answer lines rendered
    stu_doc = Document(io.BytesIO(stu_bytes))
    assert any(p.style.name == "TOSLine" for p in stu_doc.paragraphs)

    # PDF bridge also preserves all 5 shared A-E options inside the single box (not truncated to A only)
    doc["meta"].update(revision=1, version_digest="e" * 64, updated_at="2026-12-25T00:00:00Z")
    stu_pdf = render_locked_document(
        doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False
    )
    assert stu_pdf.content.startswith(b"%PDF-")
    import pypdfium2 as pdfium
    pdf_doc = pdfium.PdfDocument(stu_pdf.content)
    pdf_text = "\n".join(pdf_doc[i].get_textpage().get_text_range() for i in range(len(pdf_doc)))
    pdf_doc.close()
    for opt_text in ("Never buy products.", "Learn more.", "Keep as pets.", "Ask others.", "Be careful."):
        assert pdf_text.count(opt_text) == 1
    assert "Which sentence can be put in" not in pdf_text

    # Teacher edition keeps ALL 11 questions, answers, and explanations
    tea_mat = to_material(doc, audience="teacher")
    tea_bytes = render_word_bytes(tea_mat, "teacher")
    assert zipfile.ZipFile(io.BytesIO(tea_bytes)).testzip() is None
    tea_text = _all_docx_text(tea_bytes)
    for expected in (
        "1.（2 分）A",
        "2.（2 分）B",
        "3.（2 分）E",
        "4.（2 分）D",
        "5.（2 分）I can tell my friends to protect wild animals.",
        "6.（1 分）stronger",
        "7.（1 分）month",
        "8.（1 分）cross",
        "9.（1 分）traffic",
        "10.（1 分）climbed",
        "11.（1 分）on",
    ):
        assert expected in tea_text


def test_task_reading_shared_options_without_embedded_options_line():
    """When passage_body does NOT embed an 'Options:' line, shared A-E box is still rendered once."""
    raw = (
        "标题：任务型阅读无内嵌选项行测试\n"
        "大题：任务型阅读 | 任务型阅读 | 2\n"
        "材料：\n"
        "Read the tips.\n"
        "(1)____ Sleep early.\n"
        "(2)____ Drink water.\n"
        "材料结束\n"
        "1. Which sentence can be put in (1)?\n"
        "A. Rest well.\nB. Stay hydrated.\nC. Eat fast food.\n"
        "答案：A\n解析：早睡。\n"
        "2. Which sentence can be put in (2)?\n"
        "A. Rest well.\nB. Stay hydrated.\nC. Eat fast food.\n"
        "答案：B\n解析：喝水。\n"
    )
    doc = _make_doc("p14_tr_noembed", "english", raw)
    stu_bytes = render_word_bytes(to_material(doc, "student"), "student")
    stu_text = _all_docx_text(stu_bytes)
    assert stu_text.count("Rest well.") == 1
    assert stu_text.count("Stay hydrated.") == 1
    assert stu_text.count("Eat fast food.") == 1
    assert "Which sentence can be put in" not in stu_text


def test_math_non_uniform_120_score_material_and_plan_export(tmp_path: Path):
    """Non-uniform points_value [6,6,8,8,10,10,12,12] sums to 120 without dropping points."""
    app = main_mod.create_app(data_dir=tmp_path)
    client = TestClient(app)

    lines = [
        "标题：八上数学非均匀分值120分校验",
        "大题：选择题 | 选择题 | 3",
    ]
    for i in range(1, 11):
        lines.extend([f"{i}. 选择题{i}（　　）", "A. 1", "B. 2", "C. 3", "D. 4", "答案：A", "解析：略。"])
    lines.append("大题：填空题 | 填空题 | 3")
    for i in range(11, 17):
        lines.extend([f"{i}. 填空题{i}______。", "答案：1", "解析：略。"])
    lines.append("大题：解答题 | 解答题 | 6")
    for idx, pts in enumerate([6, 6, 8, 8, 10, 10, 12, 12], start=17):
        stem = f"{idx}. 如图，在 Rt△ABC 中求 CD。" if idx == 22 else f"{idx}. 解答题{idx}。"
        lines.extend([stem, f"分值：{pts}", "答案：3", "解析：略。"])

    doc = _make_doc("p14_math_120", "math", "\n".join(lines))
    mat = to_material(doc, "student")
    assert mat["total_score"] == 120

    plan = draft_check.plan_export(doc)
    assert plan["original_question_count"] == 24
    assert plan["original_total_score"] == 120
    assert plan["new_total_score"] == 120
    assert plan["unready_question_nos"] == [22]

    created = client.post("/api/papers", json=doc).json()["document"]
    resp = client.post(
        f"/api/papers/{created['meta']['id']}/export",
        json={
            "revision": created["meta"]["revision"],
            "version_digest": created["meta"]["version_digest"],
            "audience": "student",
            "format": "word",
            "print_profile": {"preset": "a4_1", "show_binding_line": False},
        },
    )
    assert resp.status_code == 422
    assert resp.json()["preflight"]["original_total_score"] == 120
    assert resp.json()["unready_question_nos"] == [22]
