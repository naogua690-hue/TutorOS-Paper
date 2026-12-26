"""Question for to material."""
from __future__ import annotations

import re
from backend.domain.media import _filter_media_images_for_audience
from backend.draft_check import effective_question_score
from backend.exporters.projection.formatting import (
    _MATH_BRANCH_SUBJECTS, _blank_widths_for_question, _num, _table_to_markdown,
)
from backend.exporters.projection.passages import _build_group_passage
from backend.exporters.projection.rubric import (
    _parse_explicit_rubric_points,
    extract_explicit_line_score,
)
from backend.print_rules import is_binary_tf_options, is_true_false_question, map_tf_answer_from_options
from backend.text_parser import strip_rubric_prefix
from decimal import Decimal
from typing import Any


def _project_question(
    q: dict[str, Any],
    sec: dict[str, Any],
    grp: dict[str, Any],
    *,
    q_no: int,
    sec_idx: int,
    subject_id: str,
    audience: str,
    is_first_in_group: bool,
    shared_images: list[dict[str, Any]],
    uniform_blank_width: int = 12,
) -> tuple[dict[str, Any], Decimal]:
    pts, _ = effective_question_score(q, sec)
    score_dec = pts if pts is not None else Decimal("0")
    score_val = _num(score_dec)

    stem = q.get("stem") or ""
    q_images: list[dict[str, Any]] = []
    q_tables: list[str] = []

    for m in _filter_media_images_for_audience(q.get("media") or [], audience):
        q_images.append(m)
    for m in q.get("media") or []:
        if m["type"] == "table":
            q_tables.append(_table_to_markdown(m["rows"]))

    if q_tables:
        table_md = "\n\n".join(q_tables)
        stem = f"{stem}\n\n{table_md}" if stem.strip() else table_md

    subparts_out: list[dict[str, Any]] = []
    sub_answers: list[str] = []
    for p in q.get("subparts") or []:
        p_stem = p.get("stem") or ""
        p_entry: dict[str, Any] = {"text": p_stem}
        if p.get("points_value") is not None:
            p_entry["points"] = p["points_value"]
        subparts_out.append(p_entry)
        for pm in _filter_media_images_for_audience(p.get("media") or [], audience):
            pm_copy = dict(pm)
            if not pm_copy.get("alt") or pm_copy["alt"] == "题图":
                pm_copy["alt"] = "分问题图"
            q_images.append(pm_copy)
        if audience != "student":
            p_ans = "；".join(p.get("answers") or [])
            if p_ans:
                sub_answers.append(p_ans)

    payload: dict[str, Any] = {
        "subject_id": subject_id,
        "points_value": score_val,
    }
    if q_images:
        payload["content"] = q_images
    if subparts_out:
        payload["subparts"] = subparts_out
    if q.get("answer_lines") is not None:
        lines = int(q["answer_lines"])
        if lines == 0:
            payload["answer_area"] = {"kind": "none", "lines": 0}
        else:
            from backend.print_rules import needs_working_prefix, print_profile
            task = dict(q, section_title=sec.get("title"), payload=payload)
            area_kind = "working" if needs_working_prefix(
                task, sec.get("section_type"), print_profile(subject_id)
            ) else "lines"
            payload["answer_area"] = {"kind": area_kind, "lines": lines}

    blank_widths = _blank_widths_for_question(q, uniform_blank_width)
    if blank_widths:
        payload["blank_widths"] = blank_widths

    raw_options = q.get("options") or []
    is_tf = is_true_false_question(q, sec.get("section_type") or "")
    strip_opts = is_tf and is_binary_tf_options(raw_options)
    options_texts = [] if strip_opts else [o["text"] for o in raw_options]

    projected: dict[str, Any] = {
        "id": q["id"],
        "no": q_no,
        "section": sec_idx,
        "subject_id": subject_id,
        "qtype": "true_false" if is_tf else (q.get("qtype") or "short_answer"),
        "stem": stem,
        "options": options_texts,
        "points_value": score_val,
        "payload": payload,
    }

    # Shared group passage & shared media on first question
    passage_body = _build_group_passage(grp)
    if passage_body or shared_images:
        projected["passage_id"] = grp["id"]
        projected["passage_body"] = passage_body
        if is_first_in_group and shared_images:
            projected["passage_payload"] = {
                "subject_id": subject_id,
                "content": shared_images,
            }

    # STRICT STUDENT WHITELIST: answers, explanation, rubric NEVER enter student projection
    if audience != "student":
        answers = list(q.get("answers") or [])
        if not answers and sub_answers:
            answers = sub_answers
        if strip_opts:
            answers = [map_tf_answer_from_options(a, raw_options) for a in answers]
        projected["answers"] = answers
        projected["explanation"] = (q.get("explanation") or "") if audience == "teacher" else ""
        rubric_lines = [s for s in (strip_rubric_prefix(r) for r in (q.get("rubric") or [])) if s]
        if audience == "teacher" and rubric_lines:
            n = len(rubric_lines)
            hide_auto_points = False
            if score_dec > 0:
                explicit_pts = _parse_explicit_rubric_points(rubric_lines, score_dec)
                if explicit_pts is not None:
                    step_pts_list = explicit_pts
                else:
                    # Never print fake auto-even numbers when any line carries conflicting explicit points.
                    has_explicit_marks = any(
                        extract_explicit_line_score(line) is not None or bool(re.search(r"\d+(?:\.\d+)?\s*分", line))
                        for line in rubric_lines
                    )
                    if has_explicit_marks:
                        hide_auto_points = True
                    if score_dec == int(score_dec) and int(score_dec) >= n:
                        unit = Decimal("1")
                    elif score_dec * 2 == int(score_dec * 2) and int(score_dec * 2) >= n:
                        unit = Decimal("0.5")
                    else:
                        unit = Decimal("0.1")
                    total_units = int(score_dec / unit)
                    base_units, rem = divmod(total_units, n)
                    step_pts_list = [_num((base_units + (1 if i < rem else 0)) * unit) for i in range(n)]
            else:
                step_pts_list = [1 for _ in rubric_lines]
            payload["rubric"] = {
                "max_points": score_val if score_val > 0 else n,
                "hide_auto_points": hide_auto_points,
                "methods": [
                    {
                        "name": "评分参考",
                        "steps": [{"points": pts, "criterion": line} for pts, line in zip(step_pts_list, rubric_lines)],
                    }
                ],
            }
    else:
        projected["answers"] = []
        projected["explanation"] = ""

    return projected, score_dec
