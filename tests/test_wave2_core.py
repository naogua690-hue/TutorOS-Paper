"""Offline regressions from Attempt 16, using only the relevant question fragments."""
import io
from copy import deepcopy
from unittest.mock import patch

from docx import Document
from backend.diagrams import render_diagram
from backend.exporters.preflight import plan_export
from backend.exporters.word.assembly import render_word_bytes
from backend.figures.variants import build_split_diagram_specs
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


def draft(text, subject="english"):
    return parse_paste_text("标题：测试\n" + text, subject_id=subject)["draft"]


def test_spelling_and_letter_have_one_writing_area_before_signature():
    paper = draft("""大题：词汇运用 | 填空题 | 1
材料：
I was (1)____ (兴奋的) because of the race.
材料结束
1. (1)____ (兴奋的)
答案：excited
解析：形容词。
组结束
大题：书面表达 | 书面表达 | 20
2. 写一封邮件，70词。
Dear Peter,
Let me tell you about my weekend.
____________________
____________________
Yours,
Li Hua
答案：Example
解析：示例
""")
    before = deepcopy(paper)
    raw = render_word_bytes(to_material(paper), "student")
    ps = Document(io.BytesIO(raw)).paragraphs
    assert sum(p.text.count("兴奋的") for p in ps) == 1
    rows = [i for i, p in enumerate(ps) if p.style.name == "TOSLine"]
    intro = next(i for i, p in enumerate(ps) if "weekend" in p.text)
    closing = next(i for i, p in enumerate(ps) if "Yours" in p.text)
    assert intro < min(rows) < max(rows) < closing
    assert all("____________________" not in p.text for p in ps)
    assert paper == before


def test_known_vectors_render_but_solution_vectors_stay_private():
    forces = [{"label": k, "angle": a} for k, a in zip("GNFf", [-90, 90, 0, 180])]
    spec = dict(kind="force_diagram", scene="incline", angle=0, forces=forces)
    stem = "图中 G 表示重力、N 表示支持力、F 表示拉力、f 表示摩擦力。"
    student, _, _ = build_split_diagram_specs(spec, stem=stem)
    from backend.figures.physics import Drawing
    labels = []
    original = Drawing.place_free

    def capture(self, candidates, text, **kwargs):
        labels.append(text)
        return original.__get__(self, Drawing)(candidates, text, **kwargs)

    with patch.object(Drawing, "place_free", capture):
        render_diagram(student, stem=stem, sanitize=True)
    assert set("GNFf") <= set(labels)
    partial, teacher, _ = build_split_diagram_specs(spec, stem="已画出拉力 F，请画出其余力。")
    assert partial["forces"] == [forces[2]]
    assert teacher["forces"] == forces
    hidden, _, _ = build_split_diagram_specs(spec, stem="请画出物体所受的力，用 G 表示重力。")
    assert not hidden["show_forces"]


def test_conflicting_rubric_stops_formal_export_without_dropping_question():
    paper = draft("大题：书面表达 | 书面表达 | 20\n1. 写一篇短文。\n答案：范文。\n解析：测试。\n评分：内容（8分）；结构（8分）；表达（8分）")
    result = plan_export(paper)
    assert result["unready_question_nos"] == [1]
    assert result["unready_items"][0]["code"].startswith("rubric_")
    assert result["can_export"] and not result["skipped"]


def test_q10_explicit_text_evidence_does_not_trigger_option_conflict():
    paper = draft("""大题：阅读理解 | 阅读理解 | 2
材料：
Clean the street when you walk your dog. This shows your respect for others.
材料结束
10. Why should you clean the street when you walk your dog?
A. To find your dog.
B. To keep the dog warm.
C. To show respect for others.
D. To make the street beautiful.
答案：C
解析：This shows your respect for others.
组结束""")
    result = plan_export(paper)
    assert result["printable_question_count"] == 1 and not result["unready_items"]
    assert result["filtered_doc"]["sections"][0]["groups"][0]["questions"][0]["answers"] == ["C"]


def test_q19_parallel_chords_need_both_configurations_and_no_fixed_diagram():
    paper = draft(r"""大题：解答题 | 解答题 | 8
19. 已知 $\odot O$ 的半径为 $10$，弦 $AB=16$，弦 $CD=12$，且 $AB\parallel CD$。求弦 $AB$ 与 $CD$ 之间的距离。
答案：2 或 14
解析：两弦在圆心同侧或异侧。""", "math")
    result = plan_export(paper)
    assert result["printable_question_count"] == 1 and not result["unready_items"]
    q = result["filtered_doc"]["sections"][0]["groups"][0]["questions"][0]
    assert not q["media"] and q["answers"] == ["2 或 14"]


def test_letter_salutation_keeps_with_opening_and_writing_lines():
    for salutation in ("Dear Peter,", "Dear Li Hua,", "Dear Tom,", "Dear Sir/Madam,"):
        paper = draft(f"""大题：书面表达 | 书面表达 | 20
1. 写一封电子邮件，70词左右。
{salutation}
I'm glad to hear from you. Let me tell you something about my community.
____________________
____________________
Yours,
Li Hua
答案：Example
解析：示例
""")
        raw = render_word_bytes(to_material(paper), "student")
        ps = Document(io.BytesIO(raw)).paragraphs
        sal_idx = next(i for i, p in enumerate(ps) if p.text.strip() == salutation)
        intro_idx = next(i for i, p in enumerate(ps) if "I'm glad to hear from you" in p.text)
        first_line_idx = next(i for i, p in enumerate(ps) if p.style.name == "TOSLine")
        assert sal_idx < intro_idx < first_line_idx
        assert ps[sal_idx].paragraph_format.keep_with_next is True
        assert ps[intro_idx].paragraph_format.keep_with_next is True
        assert ps[first_line_idx].paragraph_format.keep_with_next is True
