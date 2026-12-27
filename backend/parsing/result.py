"""Result for text parser."""
from __future__ import annotations

import re
from typing import Any


def build_result(
    raw_source, title, sections, seen_q_numbers, parse_warnings, unparsed_blocks,
    subject_id, preset, show_binding_line, source_id, entry,
    *, explicit_minutes: int | None = None,
) -> dict[str, Any]:
    # Check question number discontinuity (warn only, never fabricate skipped questions)
    if len(seen_q_numbers) >= 2:
        expected_seq = list(range(seen_q_numbers[0], seen_q_numbers[0] + len(seen_q_numbers)))
        if seen_q_numbers != expected_seq and seen_q_numbers != list(range(1, len(seen_q_numbers) + 1)):
            parse_warnings.append(
                {
                    "level": "warning",
                    "code": "question_number_discontinuity",
                    "entity_id": sections[0]["id"] if sections else "paper",
                    "field": "sections",
                    "message": f"原始题号存在断续（{seen_q_numbers}），出卷时已按顺序连续重排。",
                }
            )

    meta: dict[str, Any] = {
        "title": title or "未命名试卷",
        "subject_id": subject_id or "general",
        "print_profile": {
            "preset": preset if preset in ("a4_1", "b4_2") else "a4_1",
            "show_binding_line": bool(show_binding_line),
        },
    }
    if title:
        m_grade = re.search(r"[一二三四五六七八九1-9]年级|[初高][一二三]", title)
        if m_grade:
            meta["grade"] = m_grade.group(0)
    raw_head = re.split(r"(?m)^\s*1\s*[.．、]", raw_source, maxsplit=1)[0]
    from backend.print_rules import extract_duration_minutes
    detected_minutes = (
        explicit_minutes
        if type(explicit_minutes) is int and 0 < explicit_minutes <= 600
        else extract_duration_minutes(f"{title}\n{raw_head}")
    )
    if detected_minutes is not None:
        meta["minutes"] = detected_minutes

    draft_doc = {
        "schema_version": "1.0",
        "meta": meta,
        "sources": [
            {
                "id": source_id,
                "entry": entry,
                "raw_source": raw_source,
            }
        ],
        "sections": sections,
        "unparsed_blocks": unparsed_blocks,
    }

    q_count = sum(len(g["questions"]) for s in sections for g in s["groups"])
    missing_answers = sum(
        1
        for s in sections
        for g in s["groups"]
        for q in g["questions"]
        if not q["answers"] and (not q["subparts"] or any(not p["answers"] for p in q["subparts"]))
    )

    return {
        "draft": draft_doc,
        "summary": {
            "question_count": q_count,
            "unparsed_count": len(unparsed_blocks),
            "missing_answer_count": missing_answers,
            "original_numbers": seen_q_numbers,
        },
        "warnings": parse_warnings,
    }
