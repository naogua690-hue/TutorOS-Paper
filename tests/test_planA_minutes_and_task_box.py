"""Plan A Step 1: exam duration extraction/header rendering & task_reading placeholder box cleanup."""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

from docx import Document

from backend.exporters.projection.material import to_material
from backend.exporters.word.assembly import render_word_bytes
from backend.exporters.word.shared import (
    _detect_shared_option_blanks,
    _is_placeholder_shared_options,
    _shared_options_box,
)
from backend.print_rules import extract_duration_minutes

PROBE_DIR = Path(
    r"G:\我的云端硬盘\AI-Handoff\ACTIVE\tutor-os\wave3_probe_g7b_english\raw_groups\group_c_new_f699760"
)


def _all_docx_text(docx_bytes: bytes) -> str:
    doc = Document(io.BytesIO(docx_bytes))
    chunks = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                chunks.append(cell.text)
    return "\n".join(chunks)


def test_extract_duration_minutes_variants():
    assert extract_duration_minutes("温州七年级下册英语期末模拟卷，满分100分，考试时间90分钟") == 90
    assert extract_duration_minutes("小学数学四年级练习，时间70分钟") == 70
    assert extract_duration_minutes("课堂小测，控制在45分钟内") == 45
    assert extract_duration_minutes("考试时间1.5小时") == 90
    assert extract_duration_minutes("建议用时1小时30分钟") == 90
    assert extract_duration_minutes("90分钟") == 90
    assert extract_duration_minutes("九上数学期中复习卷，满分120分") is None
    assert extract_duration_minutes("0分钟") is None
    assert extract_duration_minutes("700分钟") is None


def test_word_header_minutes_and_no_fake_default():
    base_doc = {
        "schema_version": "1.0",
        "meta": {"title": "九上数学期中复习卷", "subject_id": "math", "grade": "九年级"},
        "sources": [{"id": "s1", "entry": "paste", "raw_source": "1. 1+1=?\n答案：2"}],
        "sections": [
            {
                "id": "sec_1",
                "title": "选择题",
                "section_type": "choice",
                "score_each": 4,
                "groups": [
                    {
                        "id": "g1",
                        "questions": [
                            {
                                "id": "q1",
                                "qtype": "choice",
                                "stem": "1+1=?",
                                "options": [
                                    {"key": "A", "text": "1"},
                                    {"key": "B", "text": "2"},
                                    {"key": "C", "text": "3"},
                                    {"key": "D", "text": "4"},
                                ],
                                "answers": ["B"],
                                "explanation": "略。",
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                            }
                        ],
                    }
                ],
            }
        ],
    }

    # Without duration: neither student nor teacher invents a default duration
    stu_no_min = _all_docx_text(render_word_bytes(to_material(base_doc, "student"), "student"))
    tea_no_min = _all_docx_text(render_word_bytes(to_material(base_doc, "teacher"), "teacher"))
    assert "分钟" not in stu_no_min
    assert "分钟" not in tea_no_min

    # With duration=70: both student and teacher show 70 分钟
    with_min = json.loads(json.dumps(base_doc))
    with_min["meta"]["minutes"] = 70
    stu_70 = _all_docx_text(render_word_bytes(to_material(with_min, "student"), "student"))
    tea_70 = _all_docx_text(render_word_bytes(to_material(with_min, "teacher"), "teacher"))
    assert "70" in stu_70 and "分钟" in stu_70
    assert "建议时长 70 分钟" in tea_70


def test_placeholder_shared_options_suppressed_real_preserved():
    assert _is_placeholder_shared_options(["A. A", "B. B", "C. C", "D. D", "E. E"])
    assert _is_placeholder_shared_options(["A", "B", "C", "D", "E"])
    assert _is_placeholder_shared_options(["A.A", "B.B", "C.C", "D.D"])
    assert not _is_placeholder_shared_options([
        "A. We are going to buy some flower seeds first.",
        "B. We can also help them clean their rooms.",
        "C. We are going to pick up all the rubbish.",
    ])

    doc = Document()
    _shared_options_box(doc, ["A. A", "B. B", "C. C", "D. D", "E. E"], {"line_pt": 14})
    assert len(doc.tables) == 0

    passage = "Read the text. (1)____ End."
    placeholder_qs = [
        {"stem": "Choose the best sentence for blank (1).", "options": ["A", "B", "C", "D", "E"]},
        {"stem": "Choose the best sentence for blank (2).", "options": ["A", "B", "C", "D", "E"]},
    ]
    shared_opts, blank_idxs = _detect_shared_option_blanks(placeholder_qs, passage)
    assert shared_opts == []
    assert blank_idxs == {0, 1}

    real_qs = [
        {"stem": "Choose the best sentence for blank (1).", "options": ["Stay calm.", "Run away.", "Ask for help."]},
        {"stem": "Choose the best sentence for blank (2).", "options": ["Stay calm.", "Run away.", "Ask for help."]},
    ]
    real_shared, real_idxs = _detect_shared_option_blanks(real_qs, passage)
    assert real_shared == ["Stay calm.", "Run away.", "Ask for help."]
    assert real_idxs == {0, 1}


def test_group_c_probe_offline_reexport_minutes_and_task_box():
    if not PROBE_DIR.exists():
        return
    spec_data = json.loads((PROBE_DIR / "paper_spec.json").read_text(encoding="utf-8"))
    paper_data = json.loads((PROBE_DIR / "paper.json").read_text(encoding="utf-8"))

    minutes = extract_duration_minutes(spec_data["spec"]["requirement"])
    assert minutes == 90
    paper_data["meta"]["minutes"] = minutes

    stu_bytes = render_word_bytes(to_material(paper_data, "student"), "student")
    tea_bytes = render_word_bytes(to_material(paper_data, "teacher"), "teacher")

    assert zipfile.ZipFile(io.BytesIO(stu_bytes)).testzip() is None
    assert zipfile.ZipFile(io.BytesIO(tea_bytes)).testzip() is None

    stu_text = _all_docx_text(stu_bytes)
    tea_text = _all_docx_text(tea_bytes)

    # Header shows 90 分钟 on both student and teacher editions
    assert "90" in stu_text and "分钟" in stu_text
    assert "建议时长 90 分钟" in tea_text

    # Garbage A. A - E. E placeholder box and repeated blank-pointer stems are gone
    stu_doc = Document(io.BytesIO(stu_bytes))
    for tbl in stu_doc.tables:
        tbl_text = "\n".join(cell.text for row in tbl.rows for cell in row.cells)
        for letter in "ABCDE":
            assert not re.search(rf"^{letter}\.\s*{letter}\s*$", tbl_text, re.M)
    for letter in "ABCDE":
        assert not re.search(rf"^{letter}\.\s*{letter}\s*$", stu_text, re.M)
    assert "Choose the best sentence for blank (1)." not in stu_text

    # Real A-E sentences in passage and Q20 open-ended question remain intact
    for sentence in (
        "A. We are going to buy some flower seeds first.",
        "B. We can also help them clean their rooms.",
        "C. We are going to pick up all the rubbish.",
        "D. Some of us are good at singing.",
        "E. They are going to be very happy.",
    ):
        assert sentence in stu_text
    assert "What do you think of the Green Club's weekend plan?" in stu_text
