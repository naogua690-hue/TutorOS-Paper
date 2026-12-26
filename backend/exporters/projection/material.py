"""Material for to material."""
from __future__ import annotations

import re
from backend.domain.slots import direction_for, resolve, teacher_boundary
from backend.domain.media import _filter_media_images_for_audience
from backend.exporters.projection.formatting import (
    _MATH_BRANCH_SUBJECTS,
    _SUBJECT_NAMES,
    _normalize_section_type_for_print,
    _num,
    _section_uniform_blank_width,
)
from backend.exporters.projection.passages import _build_group_passage
from backend.exporters.projection.question import _project_question
from decimal import Decimal
from typing import Any


def to_material(doc: dict[str, Any], audience: str = "student") -> dict[str, Any]:
    """Project a PaperDocument 1.0 snapshot to the temporary material structure expected by print_document."""
    if audience not in ("student", "teacher", "teacher_quick"):
        raise ValueError(f"不支持的受众版本：{audience}")

    if teacher_boundary(doc):
        raise ValueError("检测到独立答案区或教师录音稿混入题目，请先核对分卷与题号。")
    meta = doc["meta"]
    subject_id = meta.get("subject_id") or "general"
    subject_name = _SUBJECT_NAMES.get(subject_id, subject_id)
    base_card_id = subject_id if subject_id in _SUBJECT_NAMES else "general"
    use_math_branch = subject_id in _MATH_BRANCH_SUBJECTS

    spec_sections: list[dict[str, Any]] = []
    paper_sections: list[dict[str, Any]] = []
    chapters: list[dict[str, Any]] = []
    math_items: list[dict[str, Any]] = []

    total_score = Decimal("0")
    q_no = 0

    for sec_idx, sec in enumerate(doc.get("sections", [])):
        sec_type = _normalize_section_type_for_print(sec.get("section_type") or "general")
        uniform_blank_width = _section_uniform_blank_width(sec)
        score_each = sec.get("score_each")
        if score_each is None:
            score_each = 0
        direction = sec.get("student_direction") or ""

        groups = sec.get("groups") or []
        if len(groups) == 1:
            group = groups[0]
            qs = group.get("questions") or []
            layout = resolve(group.get("passage_body") or "", qs, q_no + 1, sec_type)
            direction = direction_for(sec_type, direction, qs, layout, q_no + 1)

        spec_sections.append(
            {
                "title": sec.get("title") or f"大题 {sec_idx + 1}",
                "section_type": sec_type,
                "score_each": score_each,
                "student_direction": direction,
            }
        )
        chapters.append(
            {
                "title": sec.get("title") or f"大题 {sec_idx + 1}",
                "blocks": [{"student_direction": direction}],
            }
        )

        projected_groups: list[dict[str, Any]] = []
        for grp in sec.get("groups", []):
            shared_images = _filter_media_images_for_audience(grp.get("media") or [], audience)
            for si in shared_images:
                if not si.get("alt") or si["alt"] == "题图":
                    si["alt"] = "材料题图"
            passage_body = _build_group_passage(grp)
            grp_questions: list[dict[str, Any]] = []
            for idx_in_grp, q in enumerate(grp.get("questions", [])):
                q_no += 1
                proj_q, q_score = _project_question(
                    q,
                    sec,
                    grp,
                    q_no=q_no,
                    sec_idx=sec_idx,
                    subject_id=subject_id,
                    audience=audience,
                    is_first_in_group=(idx_in_grp == 0),
                    shared_images=shared_images,
                    uniform_blank_width=uniform_blank_width,
                )
                total_score += q_score
                grp_questions.append(proj_q)
                if use_math_branch:
                    math_items.append(proj_q)

            projected_groups.append(
                {
                    "passage_id": grp["id"],
                    "passage_body": passage_body,
                    "questions": grp_questions,
                }
            )
        paper_sections.append({"groups": projected_groups})

    material: dict[str, Any] = {
        "title": meta.get("title") or "未命名试卷",
        "subject_id": subject_id,
        "total_score": _num(total_score),
        "resolved_spec": {
            "subject_id": subject_id,
            "subject_name": subject_name,
            "base_card_id": base_card_id,
            "print_profile": {},
            "sections": spec_sections,
        },
        "paper": {"sections": paper_sections},
        "chapters": chapters,
    }
    if use_math_branch:
        material["math_items"] = math_items
    minutes = meta.get("minutes")
    if not (isinstance(minutes, int) and not isinstance(minutes, bool) and 0 < minutes <= 600):
        raw_header = str(meta.get("title") or "")
        sources = doc.get("sources") or []
        if sources and isinstance(sources[0], dict):
            raw_src = str(sources[0].get("raw_source") or "")
            head = re.split(r"(?m)^\s*1\s*[.．、]", raw_src, maxsplit=1)[0]
            raw_header = f"{raw_header}\n{head}"
        from backend.print_rules import extract_duration_minutes
        minutes = extract_duration_minutes(raw_header)
    if isinstance(minutes, int) and not isinstance(minutes, bool) and 0 < minutes <= 600:
        material["minutes"] = minutes
    grade = str(meta.get("grade") or "").strip()
    if not grade:
        m_grade = re.search(r"[一二三四五六七八九1-9]年级|[初高][一二三]", str(meta.get("title") or ""))
        if m_grade:
            grade = m_grade.group(0)
    if grade:
        material["grade"] = grade
        material["resolved_spec"]["grade"] = grade
    return material
