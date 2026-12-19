import io
import json
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

from docx import Document
from fastapi.testclient import TestClient

from backend import paper_ai
from backend.main import create_app
from backend.print_rules import answer_area, print_profile, section_break
from backend.render_word import render_word_bytes
from backend.structured import detect_requested_count, lint_student_question, unpack
from backend.text_parser import parse_paste_text
from backend.to_material import to_material
from backend.word_edition import read_edition
from backend.word_rich import _bind_blank_clues
from tutoros_typst.ast import RenderProfile
from tutoros_typst.compiler.ast_compiler import ASTToTypstCompiler


def test_dynamic_writing_lines_and_section_break():
    eng = print_profile("english")
    assert answer_area({"stem": "写三句英语，分别说明昨晚七点、八点、九点在做什么。"}, "writing", eng) == ("lines", 4)
    assert answer_area({"stem": "写 3 句话介绍你的周末。"}, "writing", eng) == ("lines", 4)
    assert answer_area({"stem": "Write 3 sentences about your hobby."}, "writing", eng) == ("lines", 4)
    assert answer_area({"stem": "请写一段话，描述你上周经历的一件事。", "points_value": 4}, "writing", eng) == ("lines", 5)
    area, lines = answer_area({"stem": "Write an email of about 80 words."}, "writing", eng)
    assert area == "lines" and 10 <= lines <= 14
    zh = print_profile("chinese")
    assert answer_area({"stem": "写一篇不少于 600 字的记叙文。"}, "writing", zh)[0] == "essay_grid"

    assert not section_break("writing", {"stem": "写三句话。"}, eng, True)
    assert not section_break("writing", {"stem": "写一段话。", "points_value": 4}, eng, True)
    assert section_break("writing", {"stem": "Write about 100 words."}, eng, True)


def test_dynamic_blank_widths_and_clue_binding(tmp_path):
    raw = (
        "标题：时态对比\n"
        "大题：动词填空 | grammar | 2\n"
        "说明：用括号内动词的适当形式填空。\n"
        "1. He ____ (ring) me, but I ____ (not answer) the phone.\n"
        "答案：rang | didn't answer/did not answer\n"
        "解析：测试。\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    stu_mat = to_material(doc, audience="student")
    q = stu_mat["paper"]["sections"][0]["groups"][0]["questions"][0]
    # Never leak answer strings into student material.
    assert q["answers"] == []
    assert "didn't" not in json.dumps(stu_mat, ensure_ascii=False)
    widths = q["payload"]["blank_widths"]
    assert len(widths) == 2
    assert widths[0] < widths[1]

    # Clue binding glues blank + (clue) with non-breaking space.
    bound = _bind_blank_clues("so he __________ (not answer) my call.")
    assert "__________\u00a0(not\u00a0answer)" in bound

    docx_bytes = render_word_bytes(stu_mat, "student")
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
        assert "didn't" not in xml
        assert ("_" * widths[0]) + "\u00a0(ring)" in xml
        assert ("_" * widths[1]) + "\u00a0(not\u00a0answer)" in xml

    # Header and identity live in separate centered paragraphs.
    parsed_docx = Document(io.BytesIO(docx_bytes))
    assert parsed_docx.paragraphs[0].style.style_id == "TOSHeader"
    assert parsed_docx.paragraphs[0].text == "时态对比"
    assert parsed_docx.paragraphs[1].style.style_id == "TOSIdentity"
    assert "姓名：" in parsed_docx.paragraphs[1].text
    assert "得分：" in parsed_docx.paragraphs[1].text

    # Typst bridge keeps blank + (clue) inside a single #box[...] and spreads identity bar evenly.
    edition = read_edition(docx_bytes, tmp_path, "时态对比")
    compiled = ASTToTypstCompiler.compile(edition.ast, RenderProfile(mode="student_exam", paper="a4", columns=1))
    assert '#box[#text("' + ("_" * widths[0]) + '")#text("\\u{a0}(ring)")]' in compiled.typst_code or (
        '#box[#text("' + ("_" * widths[0]) + '")#text("\u00a0(ring)")]' in compiled.typst_code
    )
    assert '#box[#text("' + ("_" * widths[1]) + '")#text("\u00a0(not\u00a0answer)")]' in compiled.typst_code
    assert "#h(1fr)" in compiled.typst_code
    assert "姓名：________" in compiled.typst_code
    assert "得分：____/" in compiled.typst_code


def test_reasoning_routing_for_stem_vs_humanities(tmp_path, monkeypatch):
    for subj in ("math", "zj_science", "physics", "chemistry"):
        assert paper_ai.needs_reasoning(subj, "", "generate") is True
    for subj in ("english", "chinese", "zj_social", "general"):
        assert paper_ai.needs_reasoning(subj, "", "generate") is False
    assert paper_ai.needs_reasoning("", "学科：英语\n出6道填空", "generate") is False
    assert paper_ai.needs_reasoning("", "学科：数学\n解方程", "generate") is True

    fake = Mock()
    fake.settings.max_tokens = 8192
    fake.chat.return_value = SimpleNamespace(content="测试", served_model="mock", usage_known=False, finish_reason="stop")
    monkeypatch.setattr(paper_ai, "client", lambda: fake)
    c = TestClient(create_app(tmp_path))
    headers = {"Origin": "http://testserver", "X-Paper-Action": "generate"}

    c.post("/api/ai/generate", headers=headers, json={"prompt": "学科：英语\n练时态", "subject_id": "english"})
    assert fake.chat.call_args.kwargs["reasoning"] is False

    c.post("/api/ai/generate", headers=headers, json={"prompt": "学科：数学\n练方程", "subject_id": "math"})
    assert fake.chat.call_args.kwargs["reasoning"] is True


def test_local_anti_leak_and_count_mismatch_warnings():
    assert detect_requested_count("初二语法，共输出 6 题") == 6
    assert detect_requested_count("给六道题专门练练") == 6
    assert detect_requested_count("15 分钟小练习") is None

    issues = lint_student_question(1, "提示：圈主语→想be动词。\nI ___ ___ TV. (watch)", "fill")
    assert any("提示" in msg for msg in issues)

    tense_issues = lint_student_question(2, "用一般过去时填空：She ____ home.", "grammar")
    assert any("时态" in msg for msg in tense_issues)

    # Writing task asking students to use a tense must not falsely trigger tense-leak warning.
    writing_issues = lint_student_question(3, "请用一般过去时和过去进行时写三句话。", "writing")
    assert writing_issues == []

    inflated = lint_student_question(1, "I ___ ___ TV.\nShe ___ ___ books.\nThey ___ ___ games.", "fill")
    assert any("合并为一题" in msg for msg in inflated)

    payload = {
        "title": "英语小测",
        "target": {"count": 4},
        "sections": [
            {
                "name": "填空",
                "type": "fill",
                "points": 2,
                "questions": [
                    {"stem": "提示：圈主语。\nI ___ ___ TV. (watch)\nShe ___ ___ TV. (watch)", "answer": "was|watching|was|watching", "explanation": "x"}
                ],
            }
        ],
    }
    res = unpack(json.dumps(payload))
    assert "warning" in res
    assert "提示" in res["warning"]
    assert "合并为一题" in res["warning"]
    assert "目标为 4 题，实际为 1 题" in res["warning"]
