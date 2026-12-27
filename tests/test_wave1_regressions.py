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
    assert answer_area({"stem": "Write five sentences about what you did last night."}, "writing", eng) == ("lines", 6)
    assert answer_area({"stem": "Write TWELVE short sentences."}, "writing", eng) == ("lines", 10)
    assert answer_area({"stem": "请写一段话，描述你上周经历的一件事。", "points_value": 4}, "writing", eng) == ("lines", 5)
    area, lines = answer_area({"stem": "Write an email of about 80 words."}, "writing", eng)
    assert area == "lines" and 10 <= lines <= 14
    zh = print_profile("chinese")
    assert answer_area({"stem": "写一篇不少于 600 字的记叙文。"}, "writing", zh)[0] == "essay_grid"

    assert not section_break("writing", {"stem": "写三句话。"}, eng, True)
    assert not section_break("writing", {"stem": "Write five sentences about last night.", "points_value": 10}, eng, True)
    assert not section_break("writing", {"stem": "写一段话。", "points_value": 4}, eng, True)
    assert section_break("writing", {"stem": "Write about 100 words."}, eng, True)


def test_uniform_blank_widths_and_clue_binding(tmp_path):
    raw = (
        "标题：时态对比\n"
        "大题：动词填空 | 语法填空 | 2\n"
        "说明：用括号内动词的适当形式填空。\n"
        "1. He ____ (ring) me, but I ____ (not answer) the phone.\n"
        "答案：rang | didn't answer/did not answer\n"
        "解析：测试。\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    doc["meta"]["minutes"] = 15
    stu_mat = to_material(doc, audience="student")
    q = stu_mat["paper"]["sections"][0]["groups"][0]["questions"][0]
    # Never leak answer strings into student material.
    assert q["answers"] == []
    assert "didn't" not in json.dumps(stu_mat, ensure_ascii=False)
    widths = q["payload"]["blank_widths"]
    assert len(widths) == 2
    assert widths[0] == widths[1]
    assert 12 <= widths[0] <= 16

    # Clue binding glues blank + (clue) with non-breaking space.
    bound = _bind_blank_clues("so he __________ (not answer) my call.")
    assert "__________\u00a0(not\u00a0answer)" in bound

    docx_bytes = render_word_bytes(stu_mat, "student")
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
        assert "didn't" not in xml
        assert ("_" * widths[0]) + "\u00a0(ring)" in xml
        assert ("_" * widths[1]) + "\u00a0(not\u00a0answer)" in xml
        footer_xml = "".join(zf.read(n).decode("utf-8") for n in zf.namelist() if n.startswith("word/footer"))
        assert "页 / 共" in footer_xml

    # Header and identity live in separate centered paragraphs, showing duration when set.
    parsed_docx = Document(io.BytesIO(docx_bytes))
    assert parsed_docx.paragraphs[0].style.style_id == "TOSHeader"
    assert parsed_docx.paragraphs[0].text == "时态对比"
    assert parsed_docx.paragraphs[1].style.style_id == "TOSIdentity"
    assert "姓名：" in parsed_docx.paragraphs[1].text
    assert "时长：15\u00a0分钟" in parsed_docx.paragraphs[1].text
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
    assert "时长：15" in compiled.typst_code
    assert "得分：____/" in compiled.typst_code


def test_uniform_choice_columns_teacher_bold_and_redundant_direction():
    raw = (
        "标题：阅读与填空\n"
        "大题：阅读理解 | 阅读理解 | 2\n"
        "说明：阅读理解\n"
        "材料：\n"
        "Tom visited the science museum last Sunday and learned a lot about trains.\n"
        "材料结束\n"
        "1. Where did Tom go?\n"
        "A. To the city science museum near the park\n"
        "B. To the zoo\n"
        "C. To school\n"
        "D. To a farm\n"
        "答案：A\n"
        "解析：原文提到博物馆。\n"
        "2. When did he go?\n"
        "A. Monday\n"
        "B. Sunday\n"
        "C. Friday\n"
        "D. Tuesday\n"
        "答案：B\n"
        "解析：原文提到周日。\n"
        "组结束\n"
        "大题：动词填空 | 语法填空 | 2\n"
        "说明：用括号内动词的适当形式填空。\n"
        "3. She ____ (read) a book.\n"
        "答案：was reading\n"
        "解析：测试。\n"
        "4. They ____ (watch) a film.\n"
        "答案：were watching\n"
        "解析：测试。\n"
        "大题：书面表达 | 书面表达 | 10\n"
        "说明：Write five sentences about what you did last night.\n"
        "5. Write five sentences about what you did last night.\n"
        "答案：I read a book last night.\n"
        "解析：注意过去时。\n"
        "评分：内容完整；语法正确\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    assert doc["sections"][2]["groups"][0]["questions"][0]["rubric"] == ["内容完整", "语法正确"]

    stu_mat = to_material(doc, audience="student")
    stu_docx = render_word_bytes(stu_mat, "student")
    stu_doc = Document(io.BytesIO(stu_docx))
    # All choice questions in the reading group stay 1-column (no TOSChoices table jump).
    assert not any(getattr(t.style, "style_id", "") == "TOSChoices" for t in stu_doc.tables)
    # Redundant directions (equal to title or equal to single writing stem) are skipped.
    dir_texts = [p.text for p in stu_doc.paragraphs if getattr(p.style, "style_id", "") == "TOSDirection"]
    assert "阅读理解" not in dir_texts
    assert "Write five sentences about what you did last night." not in dir_texts
    # No page_break_before on short 5-sentence writing section.
    sec_headings = [p for p in stu_doc.paragraphs if getattr(p.style, "style_id", "") == "TOSSection"]
    assert not any(p.paragraph_format.page_break_before for p in sec_headings)
    # Duration not set -> omitted from identity bar.
    assert "时长" not in stu_doc.paragraphs[1].text

    tea_mat = to_material(doc, audience="teacher")
    tea_docx = render_word_bytes(tea_mat, "teacher")
    tea_doc = Document(io.BytesIO(tea_docx))
    ans_paras = [p for p in tea_doc.paragraphs if getattr(p.style, "style_id", "") == "TOSAnswer"]
    # Q3 (11 chars) and Q4 (13 chars) must BOTH be bold (no <12 char random split).
    q3_ans = next(p for p in ans_paras if "was reading" in p.text)
    q4_ans = next(p for p in ans_paras if "were watching" in p.text)
    assert any(r.bold and "was reading" in r.text for r in q3_ans.runs)
    assert any(r.bold and "were watching" in r.text for r in q4_ans.runs)


def test_non_divisible_rubric_preserved_in_teacher_word_and_pdf():
    from backend.render_pdf import render_locked_document
    import pypdfium2 as pdfium

    rubric_lines = [
        "要点一：写出至少五句话并切合主题",
        "要点二：动词时态与助动词使用准确",
        "要点三：拼写标点规范行文连贯",
    ]
    for total_score in (4, 10):
        raw = (
            f"标题：主观题评分回归_{total_score}分\n"
            f"大题：书面表达 | 书面表达 | {total_score}\n"
            "1. Write five sentences about last weekend.\n"
            "答案：Last weekend I visited the park.\n"
            "解析：按内容与语言给分。\n"
            "评分：" + "；".join(rubric_lines) + "\n"
        )
        doc = parse_paste_text(raw, subject_id="english")["draft"]
        doc["meta"].update(id=f"rubric_{total_score}", revision=1, version_digest="a" * 64, updated_at="2026-12-19T00:00:00Z")
        tea_mat = to_material(doc, audience="teacher")
        steps = tea_mat["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["rubric"]["methods"][0]["steps"]
        from decimal import Decimal
        assert sum(Decimal(str(s["points"])) for s in steps) == Decimal(str(total_score))
        assert all(s["points"] > 0 for s in steps)

        word_out = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
        tea_doc = Document(io.BytesIO(word_out.content))
        word_text = "\n".join(p.text for p in tea_doc.paragraphs)
        assert "score_warning" not in word_text
        for line in rubric_lines:
            assert line in word_text

        pdf_out = render_locked_document(doc, audience="teacher", fmt="pdf", preset="a4_1", show_binding_line=False)
        with pdfium.PdfDocument(pdf_out.content) as pdf:
            pdf_text = ""
            for i in range(len(pdf)):
                page = pdf[i]
                tp = page.get_textpage()
                pdf_text += tp.get_text_range()
                tp.close()
                page.close()
        for line in rubric_lines:
            assert line in pdf_text


def test_writing_be_ing_structure_leak_warning():
    leaked = lint_student_question(
        9,
        "Write five sentences about your activities last night.",
        "writing",
        "Write what you and your family were doing last night.",
    )
    assert any("were doing" in msg for msg in leaked)

    clean = lint_student_question(
        9,
        "Write five sentences about your activities last night.",
        "writing",
        "",
    )
    assert not any("露出目标结构" in msg for msg in clean)

    adj_ok = lint_student_question(
        10,
        "Write three sentences about a trip that was boring.",
        "writing",
        "",
    )
    assert not any("露出目标结构" in msg for msg in adj_ok)


def test_reasoning_routing_for_stem_vs_humanities(tmp_path, monkeypatch):
    for subj in ("math", "zj_science", "physics", "chemistry", "biology"):
        assert paper_ai.needs_reasoning(subj, "", "generate") is True
    for subj in ("english", "chinese", "zj_social", "general"):
        assert paper_ai.needs_reasoning(subj, "", "generate") is False
    assert paper_ai.needs_reasoning("", "学科：英语\n出6道填空", "generate") is False
    assert paper_ai.needs_reasoning("", "学科：数学\n解方程", "generate") is True
    assert paper_ai.needs_reasoning("", "学科：生物\n遗传概率计算", "generate") is True
    assert paper_ai.needs_reasoning("general", "高中遗传概率计算题，2道解答题", "generate") is True
    assert paper_ai.needs_reasoning("general", "小学奥数行程问题", "generate") is True
    assert paper_ai.needs_reasoning("english", "Read a short passage about biology.", "generate") is False

    fake = Mock()
    fake.settings.max_tokens = 8192
    fake.chat.return_value = SimpleNamespace(content="测试", served_model="mock", usage_known=False, finish_reason="stop")
    monkeypatch.setattr(paper_ai, "client", lambda: fake)
    c = TestClient(create_app(tmp_path))
    headers = {"Origin": "http://testserver", "X-Paper-Action": "generate"}

    res_en = c.post("/api/ai/generate", headers=headers, json={"prompt": "学科：英语\n练时态", "subject_id": "english"})
    assert res_en.status_code == 200
    assert res_en.json()["used_reasoning"] is False
    assert fake.chat.call_args.kwargs["reasoning"] is False
    assert fake.chat.call_args.kwargs["max_tokens"] == 8192

    res_math = c.post("/api/ai/generate", headers=headers, json={"prompt": "学科：数学\n练方程", "subject_id": "math"})
    assert res_math.status_code == 200
    assert res_math.json()["used_reasoning"] is True
    assert fake.chat.call_args.kwargs["reasoning"] is True
    assert fake.chat.call_args.kwargs["max_tokens"] == 32768


def test_local_anti_leak_and_count_mismatch_warnings():
    assert detect_requested_count("初二语法，共输出 6 题") == 6
    assert detect_requested_count("初二英语，一般过去时与过去进行时对比专项训练，6 题。") == 6
    assert detect_requested_count("给六道题专门练练") == 6
    assert detect_requested_count("想用四道小练习看看他能不能慢慢自己写对。") == 4
    assert detect_requested_count("1 篇阅读（3 题）+ 1 篇语法填空（5 空）+ 1 道短写作（写 5 句话）。") == 9
    assert detect_requested_count("15 分钟小练习") is None
    # Must NEVER match template redline text ("严禁把 1 道题...")!
    assembled_prompt = (
        "【一、需求锁定】\n"
        "【本次教师原话，最高优先】初二英语，一般过去时与过去进行时对比专项训练，6 题。\n\n"
        "【二、学科实操硬红线】\n"
        "1. 题量硬约束：严禁把 1 道题膨胀成多句多空的大题组。\n\n"
        "【四、严格输出协议】\n"
    )
    assert detect_requested_count(assembled_prompt) == 6
    assert detect_requested_count("【二、学科实操硬红线】\n严禁把 1 道题膨胀成多句多空的大题组。") is None

    issues = lint_student_question(1, "提示：圈主语→想be动词。\nI ___ ___ TV. (watch)", "fill")
    assert any("提示" in msg for msg in issues)

    tense_issues = lint_student_question(2, "用一般过去时填空：She ____ home.", "grammar")
    assert any("时态" in msg for msg in tense_issues)

    en_tense_issues = lint_student_question(
        3, "Write five sentences about last night.", "writing",
        "Write five sentences about last night. Use the past continuous tense.",
    )
    assert any("英文时态" in msg for msg in en_tense_issues)
    assert any("高度重复" in msg for msg in en_tense_issues)

    copy_issues = lint_student_question(
        4, "When I ____ (arrive) at the station, my friend ____ (wait) for me at the gate.", "grammar"
    )
    assert any("照抄" in msg for msg in copy_issues)

    # Writing task asking students to use a Chinese tense must not falsely trigger tense-leak warning.
    writing_issues = lint_student_question(3, "请用一般过去时和过去进行时写三句话。", "writing")
    assert writing_issues == []

    inflated = lint_student_question(1, "I ___ ___ TV.\nShe ___ ___ books.\nThey ___ ___ games.", "fill")
    assert any("合并为一题" in msg for msg in inflated)

    payload = {
        "title": "过去进行时专项练习",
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
    res = unpack(json.dumps(payload), raw_requirement="自己写昨晚在干什么，四道小练习")
    assert "warning" in res
    assert isinstance(res["warnings"], list)
    assert any("卷头标题" in w for w in res["warnings"])
    assert any("提示" in w for w in res["warnings"])
    assert any("合并为一题" in w for w in res["warnings"])
    assert any("目标为 4 题，实际为 1 题" in w for w in res["warnings"])

    wrapped_passage = {
        "title": "阅读小练",
        "target": {"count": 1, "points": 2},
        "sections": [
            {
                "name": "语法填空",
                "type": "grammar",
                "points": 2,
                "passage": "材料：\nMia (1)____ (go) to school every day.\n材料结束",
                "questions": [{"stem": "(1)", "answer": "goes", "explanation": "三单。"}],
            }
        ],
    }
    unpacked_p = unpack(json.dumps(wrapped_passage))
    parsed_p = parse_paste_text(unpacked_p["text"], subject_id="english")
    assert parsed_p["summary"]["unparsed_count"] == 0
    assert "材料：" not in parsed_p["draft"]["sections"][0]["groups"][0]["passage_body"]
    assert "材料结束" not in parsed_p["draft"]["sections"][0]["groups"][0]["passage_body"]


def test_subjective_rubric_score_consistency_warnings():
    from backend.draft_check import check_paper
    from backend.structured import SYSTEM

    # System prompt explicitly requires scoring-point consistency without losing anti-leak rules.
    assert "采分点分值" in SYSTEM
    assert "was/were doing" in SYSTEM
    assert "true_false" in SYSTEM
    assert SYSTEM.count("严禁出现中文教学提示") == 1

    def _make_doc(questions, *, sec_type="short_answer", score_each=4):
        return {
            "meta": {"title": "采分点一致性测试", "subject_id": "zj_social"},
            "sections": [
                {
                    "id": "sec_1",
                    "title": "材料题",
                    "section_type": sec_type,
                    "score_each": score_each,
                    "groups": [{"id": "grp_1", "questions": questions}],
                }
            ],
        }

    def _q(qid, stem="结合材料回答。", answers=None, explanation="", rubric=None, qtype="short_answer",
           options=None, points_value=None, subparts=None):
        item = {
            "id": qid,
            "qtype": qtype,
            "stem": stem,
            "options": options or [],
            "answers": answers if answers is not None else ["要点一；要点二。"],
            "explanation": explanation,
            "rubric": rubric or [],
            "subparts": subparts or [],
            "media": [],
        }
        if points_value is not None:
            item["points_value"] = points_value
        return item

    # Contradictions (must emit non-blocking warning with code == rubric_score_mismatch, never error).
    bad_cases = [
        _make_doc([_q("b1", answers=["原因一；原因二。（得2分）"])], score_each=4),
        _make_doc([_q("b2", explanation="本题共2分，答出要点即可。")], score_each=4),
        _make_doc([_q("b3", rubric=["内容完整（2分）", "语言准确（2分）"])], score_each=6),
        _make_doc([_q("b4", rubric=["立意明确（3分）", "结构完整（3分）", "书写整洁"])], score_each=4),
        _make_doc([_q("b5", explanation="设未知数（1分），列方程（2分），解得结果（2分）。")], sec_type="solution", score_each=8),
        _make_doc([_q("b6", explanation="每点1分，答出任意2点得2分。")], score_each=4),
        _make_doc([_q("b7", explanation="答出一点得1分，答出两点得2分。")], score_each=4),
        _make_doc([_q("b8", subparts=[{"id": "p1", "stem": "(1)", "points_value": 4, "answers": ["略（得2分）"], "media": []}])], sec_type="solution", score_each=4),
    ]
    for doc in bad_cases:
        report = check_paper(doc)
        assert report["errors"] == [], f"unexpected errors for {doc}"
        assert any(w["code"] == "rubric_score_mismatch" and w["level"] == "warning" for w in report["warnings"]), (
            f"expected rubric_score_mismatch warning for {doc}, got {report['warnings']}"
        )

    # Normal expressions & objective questions (must NOT emit false-positive warnings).
    ok_cases = [
        _make_doc([_q("ok1", explanation="每点2分，答出任意2点得4分。")], score_each=4),
        _make_doc([_q("ok2", explanation="答出一个要点得2分，答出两个要点得4分。")], score_each=4),
        _make_doc([_q("ok3", answers=["二分之一"], explanation="分数结果是二分之一，即 1/2。")], sec_type="calculation", score_each=4),
        _make_doc([_q("ok4", explanation="用时15分钟，分母不能为0，距离3分米，十分正确。")], sec_type="calculation", score_each=4),
        _make_doc([_q("ok5", explanation="每点2分，言之有理即可。")], score_each=4),
        _make_doc([_q("ok6", explanation="步骤完整，单位漏写扣1分，计算错误扣2分。")], sec_type="calculation", score_each=4),
        _make_doc([_q("ok7", explanation="列出方程（2分），解出答案（2分）。")], sec_type="solution", score_each=4),
        _make_doc([_q("ok8", rubric=["内容切题（4分）", "结构清晰（3分）", "语言规范（3分）"])], sec_type="writing", score_each=10),
        _make_doc([_q("ok9", stem="某次竞赛答对一题得5分，答错扣2分，小明得了31分。", explanation="假设全答对得50分，每答错一题少得7分。")], sec_type="solution", score_each=5),
        _make_doc([_q("ok10", qtype="choice", options=[{"key": "A", "text": "1"}, {"key": "B", "text": "2"}], answers=["A"], explanation="（共2分）")], sec_type="choice", score_each=4),
        _make_doc([_q("ok11", explanation="满分4分，答出任意1点得2分。")], score_each=4),
        _make_doc([_q("ok12", rubric=["要点A（2分）", "要点B（2分）", "要点C（2分）"], explanation="每点2分，答出任意2点得4分。")], score_each=4),
        _make_doc([_q("ok13", rubric=["审题（1.5分）", "计算（1.5分）"])], sec_type="calculation", score_each=3),
        _make_doc([_q("ok14", answers=["解：x=2（2分）"], explanation="列方程（2分），解得 x=2（2分）。")], sec_type="solution", score_each=4),
        _make_doc([_q("ok15", rubric=["（1）列方程，得6分", "求解并作答，得6分，共12分。", "（2）计算费用，得6分", "得出结论，得2分，共8分。"])], sec_type="solution", score_each=20),
        _make_doc([_q("ok16", rubric=["概括列强侵华方式，答出四点得4分", "指出中国社会性质变化，答出半殖民地半封建社会得4分"])], sec_type="task_reading", score_each=8),
        _make_doc([_q("ok17", rubric=["概括列强侵华方式，答出四点得4分", "指出变化，答出半殖民地半封建社会得4分"], explanation="方式4分；变化4分（仅答半殖民地得2分）。")], sec_type="task_reading", score_each=8),
    ]
    for doc in ok_cases:
        report = check_paper(doc)
        assert not any(w["code"] == "rubric_score_mismatch" for w in report["warnings"]), (
            f"unexpected false-positive warning for {doc}: {report['warnings']}"
        )


def test_open_reading_and_cloze_without_options_do_not_error():
    from backend.draft_check import check_paper
    raw = (
        "标题：综合阅读测试\n"
        "大题：课外阅读 | 阅读理解 | 4\n"
        "材料：\n"
        "小蚂蚁搬米粒，叫来小伙伴一起搬回了家。\n"
        "材料结束\n"
        "1. 小蚂蚁明白了什么道理？\n"
        "答案：大家的力量大。\n"
        "解析：原文末句。\n"
        "组结束\n"
        "大题：短文填空 | 完形填空 | 2\n"
        "材料：\n"
        "She (1)____ (go) to school every day.\n"
        "材料结束\n"
        "2. (1)\n"
        "答案：goes\n"
        "解析：一般现在时。\n"
        "组结束\n"
        "大题：单项选择 | 选择题 | 2\n"
        "3. 缺选项的选择题？\n"
        "答案：A\n"
        "解析：测试。\n"
    )
    parsed = parse_paste_text(raw, subject_id="general")["draft"]
    report = check_paper(parsed)
    missing_opts = [e for e in report["errors"] if e["code"] == "missing_options"]
    assert len(missing_opts) == 1
    assert missing_opts[0]["question_no"] == 3
    q_types = [q["qtype"] for s in parsed["sections"] for g in s["groups"] for q in g["questions"]]
    assert q_types == ["short_answer", "fill", "choice"]


def test_chemistry_arrows_and_mathbb_are_known_math_commands():
    from backend.draft_check import check_math_syntax
    assert check_math_syntax(r"$\mathrm{CO_2\uparrow}$") == []
    assert check_math_syntax(r"$\mathrm{Cu(OH)_2\downarrow}$") == []
    assert check_math_syntax(r"$\mathbb{R}$") == []
    assert check_math_syntax(r"$\mathbb R$") == []
    assert check_math_syntax(r"$\mathrm{CaCO_3 \xrightarrow{\Delta} CaO + CO_2\uparrow}$") == []
    assert check_math_syntax(r"$\unknowncmd{x}$") != []


def test_new_math_commands_render_omml_and_typst_end_to_end():
    from pypdf import PdfReader
    from backend.render_pdf import render_locked_document
    from tutoros_typst.compiler.escaper import compile_math, _fallback

    formulas = [
        r"\mathbb R",
        r"\mathbb{Z}",
        r"\mathbb N",
        r"\mathbb{Q}",
        r"\mathbb{C}",
        r"\mathbf v",
        r"\mathbf{F}",
        r"\mathit x",
        r"\mathit{y}",
        r"\mathcal F",
        r"\mathcal{L}",
        r"\mathrm R",
        r"\uparrow",
        r"\downarrow",
        r"\to",
        r"\leftarrow",
        r"\implies",
        r"\iff",
        r"\Longrightarrow",
        r"\Longleftarrow",
        r"\Longleftrightarrow",
        r"\xrightarrow{\Delta}",
        r"\xrightarrow[T]{P}",
        r"\xleftarrow{a}",
        r"\xleftarrow[b]{a}",
        r"\mathrm{CaCO_3 \xrightarrow{\Delta} CaO + CO_2\uparrow}",
        r"\mathrm{Cu(OH)_2\downarrow}",
        r"\mathbb R \xrightarrow{\Delta} \mathbf v",
    ]
    for expr in formulas:
        w = []
        compiled = compile_math(expr, "latex", warnings=w)
        assert not compiled.startswith("#raw("), f"compile_math fell back for {expr}: {compiled}"
        assert _fallback(expr), f"_fallback failed for {expr}"

    raw_lines = [
        "标题：公式全集渲染验证",
        "大题：填空题 | 填空题 | 2",
        "说明：验证数学与化学公式导出。",
    ]
    for idx, expr in enumerate(formulas, 1):
        raw_lines.append(f"{idx}. 计算或表示：${expr}$。")
        raw_lines.append(f"答案：${expr}$")
        raw_lines.append(f"解析：检验 ${expr}$ 渲染。")
    doc = parse_paste_text("\n".join(raw_lines), subject_id="math")["draft"]
    doc["meta"]["id"] = "paper_math_e2e_test"
    doc["meta"]["revision"] = 1
    doc["meta"]["version_digest"] = "0" * 64

    for audience in ("student", "teacher"):
        word_out = render_locked_document(
            doc, audience=audience, fmt="word", preset="a4_1", show_binding_line=False
        )
        with zipfile.ZipFile(io.BytesIO(word_out.content)) as zf:
            xml = zf.read("word/document.xml").decode("utf-8")
        assert xml.count("<m:oMath>") >= len(formulas), f"{audience} docx missing oMath elements"
        assert "ℝ" in xml, f"{audience} docx missing ℝ"
        assert "$\\mathbb" not in xml and "\\mathbb" not in xml
        assert "$" not in xml.replace("&#36;", "") or "\\mathbb" not in xml

        pdf_out = render_locked_document(
            doc, audience=audience, fmt="pdf", preset="a4_1", show_binding_line=False
        )
        assert pdf_out.content.startswith(b"%PDF-")
        assert pdf_out.warnings == [], f"{audience} pdf warnings: {pdf_out.warnings}"
        reader = PdfReader(io.BytesIO(pdf_out.content))
        pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        assert "$" not in pdf_text, f"{audience} pdf leaked bare $: {pdf_text}"
        assert "#raw" not in pdf_text, f"{audience} pdf leaked #raw: {pdf_text}"
        assert "\\mathbb" not in pdf_text, f"{audience} pdf leaked \\mathbb: {pdf_text}"
        assert "\\xrightarrow" not in pdf_text and "\\xleftarrow" not in pdf_text


def test_compact_pdf_strictly_reduces_pages_without_truncation():
    from pathlib import Path
    from pypdf import PdfReader
    from backend.render_pdf import render_locked_document

    paper06_style = (
        "标题：九年级社会阶段练习\n"
        "大题：判断题 | 判断题 | 2\n"
        "说明：判断下列说法是否正确。\n"
        + "".join(
            f"{i}. 1689年英国议会通过《权利法案》限制国王权力，确立了议会高于王权的原则（测试题干{i}）。\n"
            "答案：正确\n解析：基础史实。\n"
            for i in range(1, 5)
        )
        + "大题：选择题 | 选择题 | 2\n"
        "说明：选出最符合题意的一项。\n"
        + "".join(
            f"{i}. 下列关于近代资产阶级革命与工业革命说法正确的是（测试{i}）\n"
            "A. 光荣革命\nB. 来克星顿枪声\nC. 攻占巴士底狱\nD. 改良蒸汽机\n"
            "答案：A\n解析：基础史实。\n"
            for i in range(5, 11)
        )
        + "大题：材料分析题 | 综合 | 6\n"
        "说明：阅读材料回答问题。\n材料：\n"
        "材料一：1689年英国通过《权利法案》，规定未经议会同意国王不得征税、废止法律。\n"
        "材料二：1776年《独立宣言》宣布人人生而平等，政府权力来自被统治者的同意。\n"
        "材料三：1789年《人权宣言》宣称人们生来自由平等，私有财产神圣不可侵犯。\n材料结束\n"
        + "".join(
            f"{i}. 根据材料分析英美法革命的共同思想主张及其历史影响（第{i}题）。\n"
            "答案：自由平等；推动资本主义发展。\n解析：分点作答。\n评分：思想（3分）；影响（3分）\n"
            for i in range(11, 14)
        )
        + "组结束\n"
        "大题：材料分析题 | 综合 | 6\n"
        "说明：阅读材料回答问题。\n材料：\n"
        "材料一：18世纪60年代英国棉纺织业出现珍妮机，1785年瓦特改良蒸汽机投入使用。\n"
        "材料二：工业革命使社会分裂为工业资产阶级和工业无产阶级，带来环境污染问题。\n材料结束\n"
        + "".join(
            f"{i}. 概括工业革命的原因、社会影响及对当今现代化建设的启示（第{i}题）。\n"
            "答案：政治前提、市场与技术。\n解析：分点作答。\n评分：原因（3分）；影响（3分）\n"
            for i in range(14, 17)
        )
        + "组结束\n"
        "大题：判断题 | 判断题 | 2\n"
        "说明：判断下列说法是否正确。\n"
        + "".join(
            f"{i}. 19世纪中期英国率先完成工业革命，成为世界上第一个工业化国家（补题{i}）。\n"
            "答案：正确\n解析：基础史实。\n"
            for i in range(17, 22)
        )
    )
    doc = parse_paste_text(paper06_style, subject_id="zj_social")["draft"]
    doc["meta"]["id"] = "paper_compact_test"
    doc["meta"]["revision"] = 1
    doc["meta"]["version_digest"] = "1" * 64

    std = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False, compact=False)
    cmp = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False, compact=True)
    std_pages = len(PdfReader(io.BytesIO(std.content)).pages)
    cmp_reader = PdfReader(io.BytesIO(cmp.content))
    cmp_pages = len(cmp_reader.pages)
    cmp_text = "\n".join(p.extract_text() or "" for p in cmp_reader.pages)

    assert cmp_pages < std_pages, f"expected compact pages ({cmp_pages}) < standard pages ({std_pages})"
    assert cmp.warnings == []
    for q_no in range(1, 22):
        assert f"{q_no}." in cmp_text, f"question {q_no} missing from compact PDF"


def test_strip_inline_passage_end_marker_and_prompt_points_guard():
    from backend.structured import SYSTEM, _strip_passage_wrappers

    assert "section.points" in SYSTEM and "严禁" in SYSTEM

    inline = "实验室有一瓶敞口放置的氢氧化钠溶液，滴加酚酞溶液，溶液变红。材料结束\n材料结束"
    assert _strip_passage_wrappers(inline) == "实验室有一瓶敞口放置的氢氧化钠溶液，滴加酚酞溶液，溶液变红。"
    assert _strip_passage_wrappers("材料：\n一段文字。材料结束") == "一段文字。"

    raw = (
        "标题：化学实验探究\n"
        "大题：实验探究 | 简答题 | 4\n"
        "说明：阅读实验过程，完成问题。\n"
        "材料：\n"
        "过滤后向滤液中滴加酚酞溶液，溶液变红。材料结束\n"
        "材料结束\n"
        "1. 写出碳酸钠的化学式。\n"
        "答案：$\\mathrm{Na_2CO_3}$\n"
        "解析：基础。\n"
        "组结束\n"
    )
    parsed = parse_paste_text(raw, subject_id="chemistry")["draft"]
    assert parsed["unparsed_blocks"] == []
    passage = parsed["sections"][0]["groups"][0]["passage_body"]
    assert "材料结束" not in passage
    assert passage.endswith("溶液变红。")

    single_line = (
        "标题：单行材料\n"
        "大题：实验探究 | 简答题 | 2\n"
        "材料：过滤后溶液变红。材料结束\n"
        "1. 为什么？\n答案：呈碱性\n解析：酚酞遇碱变红。\n组结束\n"
    )
    parsed2 = parse_paste_text(single_line, subject_id="chemistry")["draft"]
    assert parsed2["unparsed_blocks"] == []
    assert parsed2["sections"][0]["groups"][0]["passage_body"] == "过滤后溶液变红。"


def test_structured_unpack_per_question_points_and_section_total_split():
    from backend.draft_check import check_paper

    payload = json.dumps({
        "title": "近代史测试",
        "target": {"count": 2, "points": 16, "minutes": 20},
        "sections": [{
            "name": "史料分析",
            "type": "short_answer",
            "points": 16,
            "instruction": "阅读材料回答。",
            "passage": "材料一：示例。",
            "questions": [
                {
                    "stem": "(1) 指出权益。",
                    "answer": "通商与割地。",
                    "explanation": "通商（3分），割地（3分）。",
                    "rubric": ["答出通商得3分", "答出割地得3分"],
                },
                {
                    "stem": "(2) 分析变化。",
                    "answer": "转向资本输出。",
                    "explanation": "变化（4分），影响（6分）。",
                    "rubric": ["指出变化得4分", "分析影响得6分"],
                },
            ],
        }],
    }, ensure_ascii=False)
    unpacked = unpack(payload)
    assert "分值：6" in unpacked["text"]
    assert "分值：10" in unpacked["text"]
    parsed = parse_paste_text(unpacked["text"], subject_id="zj_social")["draft"]
    report = check_paper(parsed)
    assert report["errors"] == []
    assert not any(w["code"] == "rubric_score_mismatch" for w in report["warnings"])
    qs = [q for s in parsed["sections"] for g in s["groups"] for q in g["questions"]]
    assert [q["points_value"] for q in qs] == [6, 10]

    # Explicit per-question points also pass through cleanly.
    explicit_payload = json.dumps({
        "title": "明确分值测试",
        "target": {"count": 2, "points": 10, "minutes": 10},
        "sections": [{
            "name": "简答",
            "type": "short_answer",
            "points": 4,
            "instruction": "作答。",
            "questions": [
                {"stem": "第一问", "points": 4, "answer": "甲", "explanation": "要点（4分）", "rubric": ["要点得4分"]},
                {"stem": "第二问", "points": 6, "answer": "乙", "explanation": "要点（6分）", "rubric": ["要点得6分"]},
            ],
        }],
    }, ensure_ascii=False)
    exp_unpacked = unpack(explicit_payload)
    exp_parsed = parse_paste_text(exp_unpacked["text"], subject_id="zj_social")["draft"]
    exp_qs = [q for s in exp_parsed["sections"] for g in s["groups"] for q in g["questions"]]
    assert [q["points_value"] for q in exp_qs] == [4, 6]
    assert check_paper(exp_parsed)["warnings"] == []


def test_to_material_uses_explicit_rubric_points_and_falls_back():
    from decimal import Decimal
    from backend.render_pdf import render_locked_document
    from backend.to_material import _parse_explicit_rubric_points
    import pypdfium2 as pdfium

    # Paper 14 Q10 exact case: [4, 12, 4, 2] -> 22
    q10_rubric = [
        "论题明确，得4分",
        "史实准确、史论结合，得12分",
        "逻辑清晰、结构完整，得4分",
        "结论升华，得2分",
    ]
    assert _parse_explicit_rubric_points(q10_rubric, Decimal("22")) == [4, 12, 4, 2]

    # Mixed explicit formats (parentheses, colon, 给/计/占) and decimals
    assert _parse_explicit_rubric_points(["要点一（1.5分）", "要点二：2.5分"], Decimal("4")) == [1.5, 2.5]
    assert _parse_explicit_rubric_points(["要点一，给3分", "要点二，计2分", "要点三，占5分"], Decimal("10")) == [3, 2, 5]
    assert _parse_explicit_rubric_points(["要点一：得 4 分（史论结合）", "要点二（6分）"], Decimal("10")) == [4, 6]
    assert _parse_explicit_rubric_points(["写出3分钟内的变化，得2分", "写出4分之3的比例，得3分"], Decimal("5")) == [2, 3]

    # Non-unambiguous / excluded markers must fall back (return None)
    assert _parse_explicit_rubric_points(["每点2分", "每点2分"], Decimal("4")) is None
    assert _parse_explicit_rubric_points(["答错扣1分，其余得4分", "要点二得4分"], Decimal("8")) is None
    assert _parse_explicit_rubric_points(["最多得4分", "要点二得4分"], Decimal("8")) is None
    assert _parse_explicit_rubric_points(["要点一，任答两点得4分", "要点二得4分"], Decimal("8")) is None
    assert _parse_explicit_rubric_points(["要点一得2分；仅答一半得1分", "要点二得2分"], Decimal("4")) is None

    # No explicit points -> fallback to divmod
    assert _parse_explicit_rubric_points(["内容完整", "逻辑清晰", "语言流畅"], Decimal("10")) is None

    # Explicit sum mismatch -> fallback to divmod
    assert _parse_explicit_rubric_points(["论题明确，得4分", "史实准确，得10分"], Decimal("22")) is None

    # Full teacher projection + DOCX/PDF rendering for Paper 14 Q10 case
    raw = (
        "标题：中国近代史小论文\n"
        "大题：开放性小论文 | 书面表达 | 22\n"
        "1. 围绕主题写一篇小论文。\n"
        "答案：示例论述。\n"
        "解析：论题4分，史实12分，逻辑4分，结论2分。\n"
        "评分：" + "；".join(q10_rubric) + "\n"
    )
    doc = parse_paste_text(raw, subject_id="zj_social")["draft"]
    doc["meta"].update(id="rubric_p14_q10", revision=1, version_digest="b" * 64, updated_at="2026-12-20T00:00:00Z")
    tea_mat = to_material(doc, audience="teacher")
    steps = tea_mat["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["rubric"]["methods"][0]["steps"]
    assert [s["points"] for s in steps] == [4, 12, 4, 2]

    word_out = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
    tea_doc = Document(io.BytesIO(word_out.content))
    table_text = "\n".join(c.text for t in tea_doc.tables for r in t.rows for c in r.cells)
    all_word_text = "\n".join(p.text for p in tea_doc.paragraphs) + "\n" + table_text
    assert "4 分" in all_word_text
    assert "12 分" in all_word_text
    assert "2 分" in all_word_text
    assert "6 分" not in table_text
    assert "5 分" not in table_text

    pdf_out = render_locked_document(doc, audience="teacher", fmt="pdf", preset="a4_1", show_binding_line=False)
    with pdfium.PdfDocument(pdf_out.content) as pdf:
        chunks = []
        for i in range(len(pdf)):
            page = pdf[i]
            tp = page.get_textpage()
            chunks.append(tp.get_text_range() or "")
            tp.close()
            page.close()
        pdf_text = "\n".join(chunks)
    for expected in (
        "4 分 论题明确",
        "12 分 史实准确、史论结合",
        "4 分 逻辑清晰、结构完整",
        "2 分 结论升华",
    ):
        assert expected in pdf_text
        assert expected.split(" 分 ")[1] in all_word_text
    assert "，得" not in pdf_text and "，得" not in all_word_text
    assert [s["criterion"] for s in steps] == q10_rubric
    # Ensure no contradictory 6 分 / 5 分 step labels appear in PDF
    assert "6 分" not in pdf_text
    assert "5 分" not in pdf_text

    # Fallback case via to_material: sum mismatch falls back to divmod [6, 6, 5, 5] for 22 / 4 items
    mismatch_doc = parse_paste_text(
        "标题：回退测试\n大题：解答 | 简答题 | 22\n1. 测试。\n答案：答。\n解析：析。\n"
        "评分：要点一，得4分；要点二，得10分；要点三，得3分；要点四，得2分\n",
        subject_id="zj_social",
    )["draft"]
    mismatch_mat = to_material(mismatch_doc, audience="teacher")
    m_steps = mismatch_mat["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["rubric"]["methods"][0]["steps"]
    assert [s["points"] for s in m_steps] == [6, 6, 5, 5]

