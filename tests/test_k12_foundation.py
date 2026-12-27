"""Offline regressions across response shapes, figures and shared blanks."""
import io
import json
import zipfile

import pypdfium2 as pdfium
import pytest
from docx import Document

from backend.diagrams import render_diagram
from backend.domain.slots import cloze_collision, direction_for, exceeds_limit, resolve
from backend.exporters.preflight import plan_export
from backend.exporters.word.shared import _is_passage_inline_blank_only
from backend.figures.normalize import _normalize_diagram_spec
from backend.figures.quantities import native_svg
from backend.figures.registry import RENDERERS
from backend.generation.illustrations import _synthesize_stats_diagram_from_passage, route_quantity
from backend.generation.requirements import extract_teacher_requirement
from backend.print_rules import needs_working_prefix, print_profile
from backend.render_pdf import _density_warning, render_locked_document
from backend.response_layout import grid_for
from backend.schema import compute_version_digest
from backend.structured import unpack
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


def paper(text, subject="math"):
    return parse_paste_text(text, subject_id=subject)["draft"]


def render(doc, fmt="word", images=None):
    doc["meta"].update(id="test-k12", revision=1)
    doc["meta"]["version_digest"] = compute_version_digest(doc)
    return render_locked_document(doc, audience="student", fmt=fmt, preset="a4_1",
                                  show_binding_line=False, image_resolver=images).content


@pytest.mark.parametrize("title, stem, cols", [
    ("听写", "春天", 4), ("词形转换", "beautiful ____", 3),
    ("直接写得数", "360÷6=", 4), ("解方程", "2x+3=7", 2),
    ("化简求值", "2(x+3)−4x", 2), ("配平", "H2+O2→H2O", 2),
    ("计算", "求证两条直线平行", 0), ("实验探究", "说明理由", 0),
])
def test_response_shape_protects_manual_space_and_context(title, stem, cols):
    q = dict(stem=stem, points_value=2)
    grid = grid_for(q, "general", title)
    assert (grid.columns if grid else 0) == cols
    for override in [dict(payload={"answer_area": {"kind": "none"}}), dict(passage_id="p"),
                     dict(payload={"subparts": [{"text": "求证"}]}), dict(options=["A", "B"]),
                     dict(payload={"content": [{"type": "image"}]})]:
        assert grid_for({**q, **override}, "general", title) is None


def test_grid_rows_keep_working_height_and_survive_word_to_typst():
    lines = ["标题：运算", "大题：口算 | 计算题 | 1"]
    lines += [f"{n}. {n}+5=\n答案：{n+5}" for n in range(1, 9)]
    lines += ["大题：竖式计算 | 计算题 | 3", "9. 213×5\n答案：1065", "10. 215×5\n答案：1075"]
    doc = paper("\n".join(lines))
    tables = [t for t in Document(io.BytesIO(render(doc))).tables if t.style.name == "TOSPractice"]
    assert [(len(t.columns), len(t.rows)) for t in tables] == [(4, 2), (2, 1)]
    assert tables[1].rows[0].height.mm > 36 and "cantSplit" in tables[1].rows[0]._tr.xml
    with pdfium.PdfDocument(render(doc, "pdf")) as pdf:
        assert len(pdf) == 1
        text = pdf[0].get_textpage().get_text_bounded()
        assert "解：" not in text and "213" in text and "215" in text
    assert _density_warning(to_material(doc), 5, .78)
    assert not _density_warning(to_material(doc), 1, .78)


def test_senior_proof_keeps_prefix_beside_question_in_both_outputs():
    doc = paper("标题：高二证明练习\n大题：证明题 | 解答题 | 8\n" + "\n".join(
        f"{i}. 已知实数 x，证明第{i}式：x²+{i}≥0。\n答案：平方非负。" for i in range(1, 10)))
    ps = Document(io.BytesIO(render(doc))).paragraphs
    heads = [i for i, p in enumerate(ps) if p.text == "解："]
    assert len(heads) == 9
    assert all(ps[i-1].paragraph_format.keep_with_next and ps[i].paragraph_format.keep_with_next for i in heads)
    with pdfium.PdfDocument(render(doc, "pdf")) as pdf:
        assert len(pdf) > 1
        pages = [page.get_textpage().get_text_bounded() for page in pdf]
        assert sum(t.count("解：") for t in pages) == 9
        assert all(t.count("证明第") == t.count("解：") for t in pages)


@pytest.mark.parametrize("subject", ["math", "physics", "chemistry", "science", "zj_science"])
def test_quantitative_work_but_not_generic_questions(subject):
    p = print_profile(subject)
    assert needs_working_prefix(dict(section_title="计算题", stem="求物体的质量"), "solution", p)
    assert not needs_working_prefix(dict(section_title="实验探究", stem="解释现象"), "solution", p)
    assert not needs_working_prefix(dict(section_title="配平方程式"), "calculation", p)
    assert not needs_working_prefix(dict(section_title="解答题"), "solution", print_profile("history"))


SPECS = {
    "triangle": dict(type="right_triangle", legs=[3, 4]),
    "quadrilateral": dict(kind="rectangle", width=7, height=3),
    "circle": dict(kind="圆", radius=4),
    "number_line": dict(kind="数轴", range=[-3, 3], interval=dict(start=-1, end=2, left_open=True, right_open=False)),
    "function": dict(type="plot", formula="y=2*x-1", domain=[-2, 3], range=[-5, 6]),
    "conic": dict(kind="ellipse", a=4, b=3),
    "solid_geometry": dict(kind="cube", side=5),
    "force_diagram": dict(kind="受力图", scene="horizontal", forces=[dict(label="G", angle=-90)]),
    "meter": dict(type="ammeter", range=[0, 3], reading=1.2, unit="A"),
    "circuit": dict(kind="simple_circuit", switch="open"),
    "timeline": dict(kind="时间轴", events=[dict(year=1900, label="甲"), dict(year=1950, label="乙")]),
    "ticket": dict(kind="ticket", event="Show", date="May 1", time="9 AM", seat="A", price="$3"),
    "segment": dict(kind="bar_model", relation="sum", data={"上午": 15, "下午": 25}),
    "objects": dict(type="object_count", counts=[4, 12]),
    **{k:dict(kind=k+"_chart", data={"红": 3, "黄": 4, "蓝": 5}) for k in ("bar", "line", "pie")},
}


@pytest.mark.parametrize("expected", list(SPECS))
def test_registered_route_with_real_parameters(expected):
    assert set(SPECS) == set(RENDERERS)
    spec = SPECS[expected]
    norm = _normalize_diagram_spec(spec)
    assert norm["kind"] == expected
    assert _normalize_diagram_spec(norm) == norm
    raw = render_diagram(spec, sanitize=True)
    assert raw.startswith(b"\x89PNG")
    if expected in {"segment", "objects"}:
        svg = native_svg(raw)
        assert b"<svg" in svg and not native_svg(raw + b"extra")
        if expected == "objects":
            assert svg.count(b"<circle") == 16


def test_quantity_svg_embedded_and_referenced_in_both_formats():
    raw = render_diagram(SPECS["segment"])
    doc = paper("标题：练习\n大题：看图列式 | 计算题 | 2\n1. 两段共多少米？\n答案：40")
    doc["sections"][0]["groups"][0]["questions"][0]["media"] = [
        dict(type="image", asset_id="a"*64, alt="两段")]
    with zipfile.ZipFile(io.BytesIO(render(doc, images=lambda _:raw))) as z:
        assert any(n.endswith(".svg") and z.read(n) == native_svg(raw) for n in z.namelist())
        assert b"svgBlip" in z.read("word/document.xml")
    with pdfium.PdfDocument(render(doc, "pdf", lambda _:raw)) as pdf:
        assert len(pdf) == 1


def test_no_fabricated_chart_on_unsupported_or_failed_diagram():
    for spec in [dict(kind="unknown"), dict(kind="circuit", branches=2, closed=True),
                 dict(kind="objects", values=[1.5, 2]), dict(kind="segment", values=[4, 6])]:
        with pytest.raises(ValueError):
            render_diagram(spec)
    bar = dict(kind="bar", data={"甲": 4, "乙": 12})
    assert route_quantity(bar, "看图列式，线段全长多少米？")["kind"] == "segment"
    assert route_quantity(bar, "看图列式，实物个数图")["kind"] == "objects"
    assert route_quantity(bar, "根据条形统计图计算总量。")["kind"] == "bar"
    with pytest.raises(ValueError):
        route_quantity(bar, "观察化学装置图")
    for prefix in ["图1", "装置图1", "电路图1", "图1 线段图"]:
        passage = prefix + "\n甲：2\n乙：4\n丙：5"
        assert _synthesize_stats_diagram_from_passage(passage) == (None, passage)
    raw = json.dumps(dict(sections=[dict(name="材料", type="reading", points=2,
        passage="条形统计图\n甲：2\n乙：4\n丙：5", questions=[dict(stem="如图，求和。", answer="11")])]))
    result = unpack(raw, save_asset=lambda _: "bad-id")
    assert all(t in result["text"] for t in ("甲：2", "乙：4", "丙：5"))


@pytest.mark.parametrize("answer,clue", [("more beautiful", "beautiful"), ("to do", "do"), ("don't forget", "not, forget")])
def test_clue_scope_word_limits_and_duplicate_numbers(answer, clue):
    stem = f"(1)____ ({clue})"
    qs = [dict(stem=stem, answers=[answer])]
    slots = resolve(f"He (51)____ ({clue}).", qs, 51, "grammar")
    entry = slots.entries[0]
    assert not slots.errors
    assert _is_passage_inline_blank_only(qs[0], slots.body, entry=entry, numbers=(1, 51))
    assert not exceeds_limit("grammar", "", "每空一词", stem, [answer], entry)
    assert exceeds_limit("fill", "单词拼写", "", stem, [answer], entry)
    assert exceeds_limit("grammar", "", "每空只填一个单词", "(1)____", [answer])
    assert "可填多词" in direction_for("grammar", "每空只填一个单词", qs, slots)
    assert resolve("He (51)____ (have).", qs, 51, "grammar").errors
    assert resolve("He (51)____.", [dict(stem="(20)____")], 51, "grammar").errors


def test_open_task_tail_and_cloze_have_independent_evidence():
    qs = [dict(stem="(1)____"), dict(stem="Why?")]
    slots = resolve("A (16)____ B.\n(17)____", qs, 16, "task_reading")
    assert slots.body == "A (16)____ B." and set(slots.entries) == {0}
    assert direction_for("task_reading", "第2题回答问题", qs, slots, 16) == "第17题回答问题"
    assert resolve("(1)____ and (1)____ then (2)____.", qs, 1, "cloze").errors
    assert cloze_collision("(20)____ a day!", (20, ""), dict(options=["What a"], answers=["A"]))
    assert not cloze_collision("(20)____ a day!", (20, ""), dict(options=["What"], answers=["A"]))


def test_mixed_key_cannot_be_exported_as_draft_and_source_scope_is_closed():
    doc = paper("标题：卷\n大题：填空题 | fill | 1\n1. 2+2=____\n大题：听力录音稿（教师朗读用） | general | 1\n2. A secret.")
    assert not plan_export(doc)["can_export"]
    with pytest.raises(ValueError, match="分卷"):
        to_material(doc)
    req = "共61题\n【补充】第1题需配图"
    assert extract_teacher_requirement("【本次教师原话（最高优先）】" + req + "\n【教师原话结束】\n【二、结构】") == req
    wordbank = json.dumps({"sections":[dict(name="选词填空", type="word_bank", points=1,
        passage="A (1)____.", questions=[dict(stem="(1)____", answer="gift")])]})
    assert unpack(wordbank, {"fragment":True, "priorPassages":"gift"})["vocabulary_retry_eligible"] is False


def test_segment_multiple_tolerance_and_algebra_grid_guard():
    inferred = route_quantity(dict(kind="segment", labels=["红花", "黄花"], values=[12, 36]), "黄花是红花的多少倍？")
    assert inferred["mode"] == "multiple"
    reversed_raw = render_diagram(dict(kind="segment", mode="multiple", labels=["黄花", "红花"], values=[36, 12], unit="朵"))
    assert reversed_raw.startswith(b"\x89PNG") and b"<svg" in native_svg(reversed_raw)
    alg = grid_for(dict(stem="a^2-b^2=", points_value=3), "calculation", "计算题")
    assert alg is not None and alg.columns == 2 and alg.height_mm == 37
    num = grid_for(dict(stem="80÷20=", points_value=1), "calculation", "计算题")
    assert num is not None and num.columns == 4 and num.height_mm == 11


def test_ratio_and_product_only_print_the_known_quantities():
    from xml.etree import ElementTree as ET

    def printed(stem, **fields):
        spec = route_quantity(dict(kind="segment", unit="朵", labels=["甲", "乙"], **fields), stem)
        return set(ET.fromstring(native_svg(render_diagram(spec))).itertext())

    for values in ([3, 12], [12, 3]):
        text = printed("看线段图列式，求几倍。", values=values)
        assert {"3朵", "12朵", "？倍"} <= text
        assert "4倍" not in text and "？朵" not in text
    for factor in (2, 7):
        text = printed("看线段图列式，求乙。", base=4, factor=factor)
        assert {"4朵", "？朵"} <= text and f"{4 * factor}朵" not in text
    for fields in (dict(base=4, factor=8), dict(base=3, factor=4, values=[3, 4]),
                   dict(base=4, factor=2.5), dict(base=3, factor=4, unknown="ratio")):
        with pytest.raises(ValueError):
            printed("求总量。", **fields)


@pytest.mark.parametrize("stem", [r"\sqrt{49}=", "x²−4＝", r"2\times x=", r"\frac{x}{2}="])
def test_symbolic_work_does_not_use_oral_spacing(stem):
    grid = grid_for(dict(stem=stem, points_value=2), "calculation", "计算题")
    assert grid and grid.columns == 2 and grid.height_mm == 37


def test_teacher_question_count_does_not_sum_blank_or_word_counts():
    from backend.generation.requirements import detect_requested_count

    req = ("随堂小测，出3道句型转换，每题2分。每题有两个独立空，每空限填一个单词。"
           "再出2道用括号中所给词正确形式填空的单句，每题2分，需要填两个词。")
    assert detect_requested_count(req) == 5
    assert detect_requested_count("3道词形转换，每题2空") == 3


def test_stacked_fractions_share_width_and_long_drills_keep_their_role():
    from backend.print_rules import needs_working_prefix

    q = dict(stem=r"化简：$\frac{a}{a-1}\cdot\frac{a^2-1}{a^2}-\frac{1}{a}$（其中 $a\neq0,1$）。",
             points_value=3, section_title="化简计算")
    grid = grid_for(q, "calculation", q["section_title"])
    assert grid and grid.columns == 2 and grid.height_mm == 37
    q["stem"] += "另写出取值限制。" * 4
    assert grid_for(q, "calculation", q["section_title"]) is None
    assert not needs_working_prefix(q, "calculation", {"working": True})
    q["stem"] += "请说明理由。"
    assert needs_working_prefix(q, "calculation", {"working": True})


@pytest.mark.parametrize("text, expected", [
    ("6道选择题，以及2道材料分析大题（其中1道配图）", 8),
    ("选择题和填空题（带1道图像题），以及2道解答题", None),
    ("基础概念选择题、1道探究题、1道计算题", None),
    ("名句默写、1篇阅读（3到4个小问）、1道作文", None),
    ("共12题，其中1道配图，2道探究题", 12),
    ("3道选择题、1篇阅读（3题）、2道简答题", 8),
])
def test_count_keeps_parent_quota_and_rejects_partial_lists(text, expected):
    from backend.generation.requirements import detect_requested_count
    assert detect_requested_count(text) == expected


def test_decade_timeline_preserves_approximation_and_rejects_bad_dates():
    from backend.figures.canvas import make_drawing
    from backend.figures.lessons import timeline

    labels = []
    drawing = make_drawing()._replace(label=lambda xy, text, **kwargs: labels.append(text))
    events = [dict(year=1840, label="甲"), dict(year="19 世纪 60 年代", label="乙"), dict(year=1894, label="丙")]
    timeline(dict(events=events), drawing)
    assert "19世纪60年代" in labels and "1860" not in labels
    assert any("间距不代表时长" in x for x in labels)
    for invalid in ("19世纪63年代", "18世纪60年代", "不详"):
        events[1]["year"] = invalid
        with pytest.raises(ValueError):
            timeline(dict(events=events), drawing)


def test_material_diagram_and_scores_survive_full_replay():
    images = {}
    def save(raw):
        images["b"*64] = raw
        return "b"*64

    group = dict(name="材料分析（一）", type="reading", points=14,
                 passage="材料一 事件时间轴如下：\n材料二 对照记录。",
                 diagram=dict(kind="timeline", events=[dict(year=1840, label="事件甲"),
                                                       dict(year="19世纪60年代", label="事件乙")]),
                 questions=[dict(stem="（1）概括。（4分）（2）分析。（6分）（3）评价。（4分）",
                                 answer="甲|乙|丙", explanation="结合两则材料作答。",
                                 rubric=["第（1）问4分：甲4分", "第（2）问6分：乙6分", "第（3）问4分：丙4分"])])
    raw = dict(title="历史练习（满分32分，限时40分钟）", target=dict(count=2, points=32, minutes=40),
               sections=[group, dict(name="材料分析（二）", type="reading", points=18, passage="材料一 另一份记录。",
                                     questions=[dict(stem="（1）概括。（6分）（2）分析。（6分）（3）评价。（6分）",
                                                     answer="甲|乙|丙", explanation="按顺序说明。")])])
    result = unpack(json.dumps(raw, ensure_ascii=False), save_asset=save)
    doc = paper(result["text"], "history")
    plan = plan_export(doc, has_asset=images.__contains__)
    assert not plan["unready_items"] and plan["original_total_score"] == 32
    qs = [g["questions"][0] for g in doc["sections"][0]["groups"]]
    assert [[p["points_value"] for p in q["subparts"]] for q in qs] == [[4, 6, 4], [6, 6, 6]]
    word = Document(io.BytesIO(render(doc, images=lambda b: images[b["asset_id"]])))
    paragraphs = word.paragraphs
    image_pos = next(i for i, p in enumerate(paragraphs) if p._p.xpath(".//w:drawing"))
    assert "时间轴" in paragraphs[image_pos - 1].text
    assert "材料二" in paragraphs[image_pos + 1].text
    assert paragraphs[0].text == "历史练习"
    assert "（一）" in [p.text for p in paragraphs] and not any(p.text == "A" for p in paragraphs)
    assert sum(p.style.name == "TOSLine" for p in paragraphs) == 22
    qs[0]["subparts"][1]["points_value"] = 3
    assert "subpart_score_sum_mismatch" in {i["code"] for i in plan_export(doc)["unready_items"]}


def test_illustrated_arithmetic_preserves_real_writing_space(tmp_path):
    from backend.word_edition import read_edition
    from backend.exporters.word.teacher import _grouped_criteria

    doc = paper("标题：练习\n大题：解决问题 | 解答题 | 6\n说明：写出算式与答语。\n"
                "1. 根据条形统计图计算平均数。\n答案：15\n解析：总数除以组数。")
    q = doc["sections"][0]["groups"][0]["questions"][0]
    q["media"] = [dict(type="image", asset_id="a"*64, alt="统计图")]
    asset = render_diagram(dict(kind="bar", values=[10, 20], labels=["甲", "乙"]))
    word = render(doc, images=lambda _: asset)
    table = Document(io.BytesIO(word)).tables[0]
    assert table.style.name == "TOSFigureWork"
    assert len(table.cell(0, 1).paragraphs) == 4 and "cantSplit" in table.rows[0]._tr.xml
    assert '"figure_work_lines":4' in read_edition(word, tmp_path).ast.model_dump_json()
    with pdfium.PdfDocument(render(doc, "pdf", lambda _: asset)) as pdf:
        assert len(pdf) == 1
    q["answer_lines"] = 5
    custom = Document(io.BytesIO(render(doc, images=lambda _: asset)))
    assert not custom.tables
    assert sum(p.style.name in {"TOSWorking", "TOSSpace", "TOSLine"} for p in custom.paragraphs) == 5
    steps = [dict(criterion=c) for c in ["第（1）问4分：甲2分", "乙2分", "第（2）问2分：丙2分"]]
    assert _grouped_criteria(steps, 2)[0][1] == ["甲2分", "乙2分"]
    assert not _grouped_criteria(steps[::-1], 2)


def test_closed_scoring_scope_warns_even_if_total_is_right_and_allows_export():
    from backend.quality.checks import check_paper

    doc = paper("大题：现代文阅读 | 阅读理解 | 5\n1. 请从内容和结构两方面分析标题的作用。\n"
                "答案：点明时间，形成线索。\n解析：内容2分+结构2分+语言或阅读效果1分=5分。", "chinese")
    def issues():
        return [i for i in check_paper(doc)["issues"] if i["code"] == "rubric_scope_mismatch"]

    assert len(issues()) == 1 and "语言" in issues()[0]["message"]
    assert not plan_export(doc)["unready_items"]
    q = doc["sections"][0]["groups"][0]["questions"][0]
    for explanation in ("内容2分+结构3分。","内容2分+结构3分+语言0分。", "可从语言谈结构，内容2分，结构3分。"):
        q["explanation"] = explanation
        assert not issues()
    q["rubric"] = ["内容（2分）", "结构（2分）", "语言（1分）"]
    assert issues()[0]["field"] == "rubric"
    q["stem"] = "从内容、结构和语言三方面赏析。"
    assert not issues()


def test_api_subparts_keep_parent_points_and_order():
    raw = dict(title="材料分析", sections=[dict(
        name="材料分析", type="reading", points=8, passage="材料一 两次记载各有侧重。",
        questions=[dict(stem="阅读材料后作答。", subparts=[dict(stem="概括。", points=3), dict(stem="比较。", points=5)],
                        answer="甲|乙", explanation="分别概括与比较。", rubric=["概括（3分）", "比较（5分）"])])])
    doc = paper(unpack(json.dumps(raw, ensure_ascii=False))["text"], "history")
    q = doc["sections"][0]["groups"][0]["questions"][0]
    assert [p["points_value"] for p in q["subparts"]] == [3, 5]
    assert q["answers"] == ["甲", "乙"]
    assert plan_export(doc)["original_total_score"] == 8 and not plan_export(doc)["unready_items"]


@pytest.mark.parametrize("extra, expected", [("所以共有两解。", 2), ("（3）第三问", 5), ("另一个答案", 5)])
def test_nested_cases_do_not_mask_a_real_answer_mismatch(extra, expected):
    doc = paper("大题：综合 | 解答题 | 8\n1. 已知条件。（1）求值。（3分）（2）分类。（5分）\n"
                "答案：（1）甲\n  （2）分情况：\n  ①正数\n  ②负数\n  " + extra + "\n解析：分类讨论。")
    q = doc["sections"][0]["groups"][0]["questions"][0]
    assert len(q["answers"]) == expected
    assert "②负数" in "\n".join(q["answers"]) and q["answers"][-1].endswith(extra)


def test_teacher_keeps_step_numbers_and_essay_paragraphs():
    from backend.exporters.word.teacher import _split_math_steps
    from backend.render_word import render_word_bytes

    assert _split_math_steps("第（1）问先求值。第（2）问代入。") == ["第（1）问先求值。", "第（2）问代入。"]
    doc = paper("大题：微写作 | 书面表达 | 10\n1. 以“风”为题写一篇短文。\n答案：略\n解析：注意细节。", "chinese")
    q = doc["sections"][0]["groups"][0]["questions"][0]
    q["answers"] = ["参考范文：", "风", "窗帘动了。", "纸飞机起飞了。"]
    word = Document(io.BytesIO(render_word_bytes(to_material(doc, audience="teacher"), "teacher")))
    paragraphs = [p.text for p in word.paragraphs]
    idx = next(i for i, text in enumerate(paragraphs) if "参考范文" in text)
    assert paragraphs[idx + 1:idx + 4] == ["风", "窗帘动了。", "纸飞机起飞了。"]
    assert q["answers"][0] == "参考范文："
