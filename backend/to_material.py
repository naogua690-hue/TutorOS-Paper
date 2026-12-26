"""Pure adapter projecting PaperDocument 1.0 snapshots into print_document material dicts.

Never mutates or writes back legacy structures. Enforces strict student-edition whitelist projection.
"""
from __future__ import annotations

from decimal import Decimal
import re
from typing import Any

from backend.draft_check import _SCORE_UNIT_EXCLUDE_FOLLOW, effective_question_score
from backend.diagrams import STUDENT_ONLY_IMG_PREFIX, TEACHER_ONLY_IMG_PREFIX
from backend.print_rules import is_binary_tf_options, is_true_false_question, map_tf_answer_from_options
from backend.text_parser import split_outside_math, strip_rubric_prefix


def _filter_media_images_for_audience(media_list: list[dict[str, Any]], audience: str) -> list[dict[str, Any]]:
    """Select student/teacher image variants using alt prefix tags without changing the JSON schema."""
    imgs = [m for m in (media_list or []) if m.get("type") == "image"]
    if not imgs:
        return []
    is_student = audience == "student"
    out: list[dict[str, Any]] = []
    for index, m in enumerate(media_list):
        if m.get("type") != "image":
            continue
        alt = str(m.get("alt") or "题图").lstrip()
        is_t = alt.startswith(TEACHER_ONLY_IMG_PREFIX)
        is_s = alt.startswith(STUDENT_ONLY_IMG_PREFIX)
        if is_student:
            if is_t:
                continue
            clean_alt = alt.removeprefix(STUDENT_ONLY_IMG_PREFIX).strip() or "题图"
        else:
            following = media_list[index + 1] if index + 1 < len(media_list) else {}
            if is_s and following.get("type") == "image" and str(following.get("alt") or "").lstrip().startswith(TEACHER_ONLY_IMG_PREFIX):
                continue
            clean_alt = alt.removeprefix(TEACHER_ONLY_IMG_PREFIX).removeprefix(STUDENT_ONLY_IMG_PREFIX).strip() or "题图"
        out.append({"type": "image", "storage": "local_store", "asset_id": m["asset_id"], "alt": clean_alt})
    return out


_SUBJECT_NAMES = {
    "english": "英语",
    "math": "数学",
    "chinese": "语文",
    "physics": "物理",
    "chemistry": "化学",
    "biology": "生物",
    "history": "历史",
    "geography": "地理",
    "politics": "道德与法治",
    "morality": "道德与法治",
    "science": "科学",
    "social": "社会",
    "it": "信息技术",
    "zj_science": "科学",
    "zj_social": "社会",
    "general": "综合",
}

_MATH_BRANCH_SUBJECTS = {"math", "physics", "chemistry", "zj_science"}

_SUBTOTAL_CLAUSE_RE = re.compile(
    rf"(?:[，,；;]\s*|[（(\[【]\s*)?(?:共(?:计)?|合计|总计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}(?:\s*[）)\]】])?\s*[。；;]?$"
)
_SUBTOTAL_INLINE_RE = re.compile(
    rf"[（(\[【]\s*(?:共(?:计)?|合计|总计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
    rf"|[，,；;]\s*(?:共(?:计)?|合计|总计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_RUBRIC_AMBIG_RE = re.compile(
    r"任意|任选|任答|最多|至多|最高|封顶|上限"
    r"|每(?:个|一)?(?:点|条|句|处|空|项|问|小问|要点|步|例|词|方面|答(?:出|对)一[点条句处])"
    r"|(?:扣|减|少得|失)\s*\d"
    r"|(?:总分(?:为)?|满分(?:为)?)\s*\d"
)
_EXPLICIT_RUBRIC_SCORE_RE = re.compile(
    rf"(?:(?<![获赢未不少])(?:可?得|给|计|占)|[（(\[【:：]\s*(?:可?得|给|计|占)?)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
    rf"|(?:^|[，,；;\s])(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*(?=[）)\]】。；;]|$)"
)


def _strip_subtotals(item: str) -> tuple[str, list[Decimal]]:
    """Strip inline/trailing subtotal clauses (e.g. '，共12分') and return (cleaned, subtotals)."""
    subs: list[Decimal] = []

    def _repl(m: re.Match[str]) -> str:
        raw = next((g for g in m.groups() if g is not None), None)
        if raw is not None:
            subs.append(Decimal(raw))
        return ""

    cleaned = _SUBTOTAL_INLINE_RE.sub(_repl, item)
    if cleaned == item:
        cleaned = _SUBTOTAL_CLAUSE_RE.sub(_repl, item)
    return cleaned.strip(), subs


_SUBPART_HEAD_SCORE_RE = re.compile(
    rf"^\s*第\s*[（(]?[一二三四五六七八九十\d]+[）)]?\s*问\s*[:：]?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_PAREN_SUBTOTAL_RE = re.compile(
    rf"[（(\[【][^）)\]】]*?(?:共(?:计)?|合计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
)


def extract_explicit_line_score(raw: str) -> Decimal | None:
    """Extract a single unambiguous per-item score from one rubric line, or None."""
    item = str(raw or "").strip()
    if not item:
        return None
    # 1) Leading explicit subpart total: "第（1）问6分：……"
    m_head = _SUBPART_HEAD_SCORE_RE.match(item)
    if m_head:
        val = Decimal(m_head.group(1))
        return val if val > 0 else None
    # 2) Single parenthetical subtotal on a compound line: "……（各1分，共3分）"
    paren_subs = _PAREN_SUBTOTAL_RE.findall(item)
    if len(paren_subs) == 1:
        # Ensure there isn't a conflicting separate leading/outer subtotal
        val = Decimal(paren_subs[0])
        if val > 0:
            return val
    cleaned, subs = _strip_subtotals(item)
    if not cleaned:
        return None
    if _RUBRIC_AMBIG_RE.search(cleaned):
        # If the line explicitly states one subtotal (e.g. "各1分，共3分"), prefer that subtotal.
        if len(subs) == 1 and subs[0] > 0:
            return subs[0]
        return None
    if re.search(r"(?:共(?:计)?|合计|总计|小计)\s*\d", cleaned):
        return None
    matches = [next(g for g in m.groups() if g is not None) for m in _EXPLICIT_RUBRIC_SCORE_RE.finditer(cleaned)]
    if len(matches) == 1:
        val = Decimal(matches[0])
        return val if val > 0 else None
    if len(subs) == 1 and subs[0] > 0:
        return subs[0]
    return None


def _parse_explicit_rubric_points(rubric_lines: list[str], score_dec: Decimal) -> list[int | float] | None:
    """Return explicit per-item points when every rubric line carries one unambiguous score summing to score_dec."""
    if not rubric_lines or score_dec <= 0:
        return None
    parsed: list[Decimal] = []
    running_sub = Decimal("0")
    for raw in rubric_lines:
        item = str(raw or "").strip()
        if not item:
            return None
        m_head = _SUBPART_HEAD_SCORE_RE.match(item)
        if m_head:
            val = Decimal(m_head.group(1))
            if val <= 0:
                return None
            parsed.append(val)
            running_sub = Decimal("0")
            continue
        paren_subs = _PAREN_SUBTOTAL_RE.findall(item)
        if len(paren_subs) == 1:
            val = Decimal(paren_subs[0])
            if val <= 0:
                return None
            parsed.append(val)
            running_sub = Decimal("0")
            continue
        cleaned, subtotals = _strip_subtotals(item)
        if not cleaned or _RUBRIC_AMBIG_RE.search(cleaned):
            if len(subtotals) == 1 and subtotals[0] > 0:
                parsed.append(subtotals[0])
                running_sub = Decimal("0")
                continue
            return None
        if re.search(r"(?:共(?:计)?|合计|总计|小计)\s*\d", cleaned):
            return None
        matches = [next(g for g in m.groups() if g is not None) for m in _EXPLICIT_RUBRIC_SCORE_RE.finditer(cleaned)]
        if len(matches) != 1:
            if len(subtotals) == 1 and subtotals[0] > 0:
                parsed.append(subtotals[0])
                running_sub = Decimal("0")
                continue
            return None
        val = Decimal(matches[0])
        if val <= 0:
            return None
        parsed.append(val)
        running_sub += val
        if subtotals:
            if any(st not in (running_sub, sum(parsed, Decimal("0")), score_dec) for st in subtotals):
                return None
            if running_sub in subtotals:
                running_sub = Decimal("0")
    if sum(parsed, Decimal("0")) != score_dec:
        return None
    return [_num(v) for v in parsed]


def _num(d: Decimal) -> int | float:
    return int(d) if d == int(d) else float(d)


def _table_to_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    header = rows[0]
    sep = ["---"] * len(header)
    lines = [
        "| " + " | ".join(str(c).replace("|", "\\|") for c in header) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for r in rows[1:]:
        lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |")
    return "\n".join(lines)


def _normalize_section_type_for_print(section_type: str) -> str:
    if section_type == "calculation":
        return "solution"
    return section_type


def _best_answer_len(ans: str) -> int:
    parts = [p.strip() for p in re.split(r"\s*/\s*", str(ans or "")) if p.strip()]
    return max((len(p) for p in parts), default=len(str(ans or "").strip()))


def _is_sentence_blank(ans: str) -> bool:
    parts = [p.strip() for p in re.split(r"\s*/\s*", str(ans or "")) if p.strip()]
    best_text = max(parts, key=len, default=str(ans or "").strip())
    words = len(best_text.split())
    return len(best_text) >= 26 or (words >= 5 and bool(re.search(r"[.?!。？！]$", best_text)))


def _section_uniform_blank_width(sec: dict[str, Any]) -> int:
    """Compute one comfortable uniform width for all short word/phrase blanks in a section."""
    short_lens: list[int] = []
    for grp in sec.get("groups", []):
        for q in grp.get("questions", []):
            if q.get("options"):
                continue
            for raw in q.get("answers") or []:
                for part in split_outside_math(str(raw), "|"):
                    token = part.strip()
                    if token and not _is_sentence_blank(token):
                        short_lens.append(_best_answer_len(token))
    max_short = max(short_lens, default=0)
    if max_short <= 10:
        return 12
    if max_short <= 15:
        return 14
    return 16


def _blank_widths_for_question(q: dict[str, Any], uniform_width: int) -> list[int]:
    if q.get("options"):
        return []
    answers = q.get("answers") or []
    if not answers:
        return []
    widths: list[int] = []
    for raw in answers:
        for part in split_outside_math(str(raw), "|"):
            token = part.strip()
            if not token:
                continue
            if _is_sentence_blank(token):
                widths.append(min(32, max(20, _best_answer_len(token) + 2)))
            else:
                widths.append(uniform_width)
    return widths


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
            area_kind = "working" if subject_id in _MATH_BRANCH_SUBJECTS else "lines"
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


_PASSAGE_WB_PREFIX_RE = re.compile(
    r"^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$",
    re.I,
)


def _build_group_passage(grp: dict[str, Any]) -> str:
    parts: list[str] = []
    word_bank = grp.get("word_bank") or []
    if word_bank:
        parts.append("备选词：" + "　".join(word_bank))
    body = (grp.get("passage_body") or "").strip()
    if body:
        if word_bank:
            body_lines = body.splitlines()
            if body_lines and _PASSAGE_WB_PREFIX_RE.match(body_lines[0].strip()):
                body = "\n".join(body_lines[1:]).strip()
        if body:
            parts.append(body)
    task_options = grp.get("task_options") or []
    if task_options:
        parts.append("\n".join(task_options))
    for m in grp.get("media") or []:
        if m["type"] == "table":
            parts.append(_table_to_markdown(m["rows"]))
    return "\n\n".join(parts).strip()


def to_material(doc: dict[str, Any], audience: str = "student") -> dict[str, Any]:
    """Project a PaperDocument 1.0 snapshot to the temporary material structure expected by print_document."""
    if audience not in ("student", "teacher", "teacher_quick"):
        raise ValueError(f"不支持的受众版本：{audience}")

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
