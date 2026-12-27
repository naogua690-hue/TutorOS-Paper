"""Assembly for render word."""
from __future__ import annotations

import json
import re
from backend.diagrams import passage_payload
from backend.domain.slots import resolve
from backend.docx_helpers import _scale_math, setup_document
from backend.exporters.word.choices import _cloze_grid, _group_choice_columns
from backend.exporters.word.common import ImageResolver
from backend.exporters.word.directions import _is_redundant_direction
from backend.exporters.word.images import _picture
from backend.exporters.word.grid import practice_grid
from backend.response_layout import grid_for, grid_runs
from backend.exporters.word.passages import _passage, compact_data_passage
from backend.exporters.word.sections import _sections
from backend.exporters.word.shared import (
    _detect_shared_option_blanks,
    _is_passage_inline_blank_only,
    _shared_options_box,
    _strip_embedded_shared_lines,
)
from backend.exporters.word.student import _student
from backend.exporters.word.styles import _styles
from backend.exporters.word.teacher import _teacher
from backend.print_rules import print_profile, section_break
from copy import deepcopy
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from io import BytesIO


def render_word_bytes(
    material: dict,
    audience: str,
    *,
    image_resolver: ImageResolver | None = None,
    name: str = "",
    date: str = "",
    compact: bool = False,
    ultra_compact: bool = False,
) -> bytes:
    """Render a projected material dict into editable Word (.docx) bytes."""
    if audience not in ("student", "teacher", "teacher_quick"):
        raise ValueError("这个 Word 版本不受支持。")
    spec = material["resolved_spec"]
    profile = {**print_profile(spec["base_card_id"], compact=compact, ultra_compact=ultra_compact), **(spec.get("print_profile") or {})}
    student = audience == "student"
    all_sections = list(_sections(material))
    total_q = sum(len(g["questions"]) for _, bundles, _ in all_sections for g in bundles)
    has_long = any(
        s["section_type"] in ("reading", "cloze", "writing") or g.get("passage_body")
        for s, bundles, _ in all_sections
        for g in bundles
    )
    practice_count = sum(
        grid_for(q, s["section_type"], s["title"] + "\n" + (direction or "")) is not None
        for s, bundles, direction in all_sections for g in bundles for q in g["questions"]
    ) if student and not has_long else 0
    if practice_count >= 4 and not compact and not ultra_compact:
        # Exercise sheets keep normal type and handwriting size, with less paragraph furniture.
        profile.update(line_pt=18, gap_pt=2, stem_space_pt=2, margin_y_mm=15, margin_x_mm=16)
    elif student and not compact and not ultra_compact and any(
        len(g["questions"]) > 1 and compact_data_passage(g.get("passage_body"))
        for _, bundles, _ in all_sections for g in bundles
    ):
        # Use the printable width for data columns and their linked questions.
        for margin in ("margin_x_mm", "margin_y_mm"):
            profile[margin] = min(profile[margin], 15)
    elif student and not compact and not ultra_compact and 1 <= total_q <= 8 and not has_long:
        profile["line_pt"] = max(profile["line_pt"], 24)
        profile["stem_space_pt"] = 10
    elif not student:
        # Tighter teacher edition typography avoids sparse 4-6 line orphan trailing rubric pages.
        if ultra_compact:
            profile["body_pt"] = min(profile["body_pt"], 8.5)
            profile["line_pt"] = min(profile["line_pt"], 10.8)
            profile["gap_pt"] = min(profile["gap_pt"], 0.4)
            profile["margin_y_mm"] = min(profile["margin_y_mm"], 8)
            profile["margin_x_mm"] = min(profile["margin_x_mm"], 10)
            profile["direction_pt"] = min(profile["direction_pt"], 8.0)
            profile["analysis_line_pt"] = 10.5
            profile["analysis_after_pt"] = 0.4
        elif compact:
            profile["body_pt"] = min(profile["body_pt"], 9.2)
            profile["line_pt"] = min(profile["line_pt"], 12.2)
            profile["gap_pt"] = min(profile["gap_pt"], 0.8)
            profile["margin_y_mm"] = min(profile["margin_y_mm"], 10)
            profile["direction_pt"] = min(profile["direction_pt"], 8.5)
            profile["analysis_line_pt"] = 11.8
            profile["analysis_after_pt"] = 0.6
        else:
            profile["body_pt"] = min(profile["body_pt"], 10.2)
            profile["line_pt"] = min(profile["line_pt"], 15.0)
            profile["gap_pt"] = min(profile["gap_pt"], 1.5)
            profile["margin_y_mm"] = min(profile["margin_y_mm"], 14)
            profile["direction_pt"] = min(profile["direction_pt"], 9.2)
            profile["analysis_line_pt"] = 13.5
            profile["analysis_after_pt"] = 0.8
    doc = setup_document([], "", None, exam_layout=True, unified=True)
    doc.sections[0].left_margin = doc.sections[0].right_margin = Mm(profile["margin_x_mm"])
    doc.sections[0].top_margin = doc.sections[0].bottom_margin = Mm(profile["margin_y_mm"])
    doc.core_properties.title = material["title"]
    doc.core_properties.subject = spec.get("subject_name") or "综合"
    doc.core_properties.keywords = "TutorOS/Print:1"
    _styles(doc, profile)

    title = material["title"]
    total = material.get("total_score", 0)
    # Hide only metadata repeated exactly in the identity line. A disagreement
    # must stay visible (including on an explicitly acknowledged draft).
    minutes = material.get("minutes")
    if type(minutes) is int and 0 < minutes <= 600:
        suffix = rf"\s*[（(]\s*满分\s*{re.escape(f'{total:g}')}\s*分[，,、]\s*限时\s*{minutes}\s*分钟\s*[）)]$"
        title = re.sub(suffix, "", title) or title
    header_p = doc.add_paragraph(style="TOSHeader")
    title_run = header_p.add_run(title)
    title_run.font.size = Pt(profile["title_pt"] if len(title) <= 20 or not student else 14)
    title_run.bold = False

    meta_p = doc.add_paragraph(style="TOSIdentity")
    border = OxmlElement("w:pBdr")
    edge = OxmlElement("w:bottom")
    for key, value in {"val": "single", "sz": "6", "color": "333333", "space": "5"}.items():
        edge.set(qn("w:" + key), value)
    border.append(edge)
    meta_p._p.get_or_add_pPr().append(border)
    has_minutes = isinstance(minutes, int) and not isinstance(minutes, bool) and 0 < minutes <= 600
    grade = str(material.get("grade") or spec.get("grade") or "").strip()
    subject_name = str(spec.get("subject_name") or "").strip()
    meta_tag = ""
    if grade and grade not in title:
        meta_tag += grade
    if subject_name and subject_name != "综合" and subject_name not in title:
        meta_tag += subject_name
    doc.core_properties.category = json.dumps(
        {"grade": grade, "minutes": minutes if has_minutes else None},
        ensure_ascii=False,
    )
    if student:
        parts = []
        if meta_tag:
            parts.append(meta_tag)
        parts.extend([f"姓名：{name or '________'}", "班级：______", "日期：________"])
        if has_minutes:
            parts.append(f"时长：{minutes}\u00a0分钟")
        parts.append(f"得分：____/{total:g}\u00a0分")
        identity = "　　".join(parts)
        run = meta_p.add_run(identity)
        run.font.size, run.bold = Pt(10), False
    else:
        label_parts = []
        if meta_tag:
            label_parts.append(meta_tag)
        label_parts.append(f"{'简答版' if audience == 'teacher_quick' else '教师版'} · 共 {total:g} 分")
        if has_minutes:
            label_parts.append(f"建议时长 {minutes} 分钟")
        label = " · ".join(label_parts)
        run = meta_p.add_run(label)
        run.font.size, run.bold = Pt(11), False

    no = section_no = 0
    for section, bundles, direction in all_sections:
        rows = [q for g in bundles for q in g["questions"]]
        if not rows:
            continue
        kind = section["section_type"]
        section_no += 1
        number = "一二三四五六七八九十"[section_no - 1] if section_no <= 10 else str(section_no)
        scores = [q.get("points_value", section["score_each"]) for q in rows]
        score_note = f"每题 {scores[0]:g} 分，" if len(set(scores)) == 1 and len(scores) > 1 else ""
        heading = doc.add_paragraph(style="TOSSection")
        heading.paragraph_format.keep_with_next = True
        first_q = dict(rows[0], section_title=section["title"], student_direction=direction or "")
        if student and section_break(kind, first_q, profile, section_no > 1):
            heading.paragraph_format.page_break_before = True
        clean_title = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", section["title"]).strip() or section["title"]
        heading.add_run(f"{number}、{clean_title}").bold = False
        points = heading.add_run(f"（{score_note}共 {sum(scores):g} 分）")
        points.bold, points.font.size = False, Pt(profile["direction_pt"])
        points._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "宋体")
        if student and direction and not _is_redundant_direction(direction, section["title"], rows):
            doc.add_paragraph(direction, "TOSDirection").paragraph_format.keep_with_next = True

        section_choice_cols = _group_choice_columns(rows) if kind == "reading" else None
        groups = grid_runs(bundles, kind, section["title"] + "\n" + (direction or "")) if student else bundles
        for index, group in enumerate(groups):
            questions = group["questions"]
            if group.get("grid"):
                practice_grid(doc, questions, no + 1, group["grid"], profile, len(set(scores)) > 1)
                no += len(questions)
                continue
            passage = group.get("passage_body")
            group_choice_cols = _group_choice_columns(questions) if (kind == "reading" or passage) else section_choice_cols
            shared = passage_payload(questions[0])
            shared_opts: list[str] = []
            shared_blank_idxs: set[int] = set()
            slots = resolve(passage or "", questions, no + 1, kind)
            passage = slots.body
            if student and passage and kind != "cloze":
                shared_opts, shared_blank_idxs = _detect_shared_option_blanks(questions, passage)
                if shared_blank_idxs - slots.entries.keys():
                    shared_opts, shared_blank_idxs = [], set()
            keep_reading_group = bool(
                student
                and kind == "reading"
                and passage
                and len(passage) <= 420
                and 1 <= len(questions) <= 2
            )
            images = [b for b in (shared or {}).get("content", []) if b.get("type") == "image"]
            split = None
            timeline = kind == "reading" and len(images) == 1 and "时间轴" in (passage or "")
            data_source = not images and kind not in ("cloze", "grammar", "word_bank") and compact_data_passage(passage)
            show_data = data_source and audience == "teacher" and not shared_opts and not slots.entries
            if (student and passage) or show_data:
                render_passage = passage
                if shared_opts:
                    remaining_qs = [
                        q
                        for qi, q in enumerate(questions)
                        if qi not in shared_blank_idxs and not _is_passage_inline_blank_only(q, passage)
                    ]
                    render_passage = _strip_embedded_shared_lines(passage, shared_opts, remaining_qs)
                # Anchor the sole timeline to its caption, ahead of the next source.
                split = re.search(r"时间轴如下[：:]\s*\n(?=\s*材料[一二三四五六七八九十\d]+)", render_passage) if timeline else None
                _passage(
                    doc,
                    render_passage[:split.end()] if split else render_passage,
                    section["title"], kind, index, no + 1, profile,
                    q_count=len(questions), show_label=len(bundles) > 1,
                    keep_with_questions=keep_reading_group or data_source,
                )
            if student or image_resolver is not None:
                for block in images:
                    fig = doc.add_paragraph(style="TOSStem")
                    fig.paragraph_format.keep_with_next = True
                    _picture(fig, image_resolver, block, compact=bool(compact) or not student,
                             ultra_compact=bool(ultra_compact),
                             width_mm=(108 if student and not compact else 90) if timeline else None)
            if student and passage and split:
                _passage(doc, render_passage[split.end():], section["title"], kind, index, no + 1,
                         profile, q_count=len(questions), show_label=False, keep_with_questions=keep_reading_group)
            if student and shared_opts:
                _shared_options_box(doc, shared_opts, profile)
            if (
                student
                and kind == "cloze"
                and profile.get("cloze_grid")
                and all(not (q.get("payload") or {}).get("content") for q in questions)
                and all(len(q.get("options", [])) == 4 for q in questions)
            ):
                _cloze_grid(doc, questions, no + 1, profile)
                no += len(questions)
                continue
            before_group = len(doc.paragraphs) if student and data_source else None
            for qi, q in enumerate(questions):
                no += 1
                score = q.get("points_value", section["score_each"])
                subsequent = q is not rows[0]
                q = deepcopy(q)
                q["subject_id"] = spec.get("subject_id") or material.get("subject_id")
                _scale_math(q, score)
                if not student:
                    before = len(doc.paragraphs)
                    _teacher(doc, no, q, score, profile, audience == "teacher_quick", image_resolver=image_resolver)
                    solution = doc.paragraphs[before:]
                    if len(solution) <= 9 and sum(len(p.text) for p in solution) <= 450:
                        for p in solution[:-1]:
                            p.paragraph_format.keep_with_next = True
                elif qi in shared_blank_idxs:
                    continue
                elif not (
                    passage
                    and qi in slots.entries
                    and _is_passage_inline_blank_only(q, passage, entry=slots.entries[qi], numbers=(qi + 1, no))
                ):
                    _student(
                        doc,
                        image_resolver,
                        no,
                        dict(q, section_title=section["title"], student_direction=direction or ""),
                        score if len(set(scores)) > 1 else None,
                        kind,
                        profile,
                        direction=direction or "",
                        subsequent=subsequent,
                        keep_next_question=keep_reading_group and qi < len(questions) - 1,
                        forced_columns=group_choice_cols,
                    )

            if before_group is not None and len(questions) <= 5:
                # Count rendered lines, including handwriting space. Never bind a long
                # answer area, a diagram or another table into the stimulus.
                group_lines = doc.paragraphs[before_group:]
                cost = sum(1 + len(p.text) // 32 for p in group_lines)
                if (cost <= 18 and all(p.style.name in ("TOSStem", "TOSLine", "TOSPart") for p in group_lines)
                        and all(not q.get("options") and not (q.get("payload") or {}).get("content") and "|" not in q.get("stem", "")
                                for q in questions)):
                    for para in group_lines[:-1]:
                        para.paragraph_format.keep_with_next = True

    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()
