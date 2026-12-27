"""Parser for text parser."""
from __future__ import annotations

import math
import re
from backend.parsing.context import has_upcoming_answer_line, has_upcoming_next_subpart, has_upcoming_subpart
from backend.parsing.delimiters import _split_answers, split_outside_math, strip_rubric_prefix
from backend.parsing.finalize import finish_question
from backend.parsing.grammar import (
    _ANSWER_RE,
    _DIRECTION_RE,
    _EXPLANATION_RE,
    _FENCE_RE,
    _GROUP_END_RE,
    _IMAGE_RE,
    _MINUTES_RE,
    _NON_CONTINUATION_LINE_RE,
    _OPTION_RE,
    _PAPER_END_RE,
    _PASSAGE_END_RE,
    _PASSAGE_INLINE_END_RE,
    _PASSAGE_START_RE,
    _POINTS_RE,
    _QUESTION_RE,
    _RUBRIC_RE,
    _SECTION_RE,
    _SECTION_SCORE_RE,
    _SUBPART_RE,
    _TITLE_RE,
    _WORD_BANK_LINE_RE,
)
from backend.parsing.questions import (
    _NON_SUBPART_SECTION_TYPES,
    _NUM_SUBPART_START_RE,
    _extract_inline_score,
    _norm_opt_cmp,
    parse_collapsed_answers,
)
from backend.parsing.result import build_result
from backend.parsing.sections import _default_qtype, _normalize_section_type, extract_word_bank_items
from backend.parsing.source import _line_spans
from typing import Any

_RUBRIC_SCORE_HINT_RE = re.compile(r"[（(]\s*\d+(?:\.\d+)?\s*分\s*[）)]|(?<![获赢未不少])得\s*\d+(?:\.\d+)?\s*分")


def _looks_like_next_question_ahead(lines: list[tuple[int, int, str]], idx: int) -> bool:
    """Return True when lines after idx contain question-level protocol fields before the next question."""
    total = len(lines)
    limit = min(total, idx + 25)
    for j in range(idx + 1, limit):
        st = lines[j][2].strip()
        if not st:
            continue
        if (
            _SECTION_RE.match(st)
            or _PASSAGE_START_RE.match(st)
            or _PASSAGE_END_RE.match(st)
            or _GROUP_END_RE.match(st)
            or _PAPER_END_RE.match(st)
            or _QUESTION_RE.match(st)
        ):
            return False
        if (
            _POINTS_RE.match(st)
            or _ANSWER_RE.match(st)
            or _EXPLANATION_RE.match(st)
            or _RUBRIC_RE.match(st)
            or _OPTION_RE.match(st)
        ):
            return True
    return False


def _is_numbered_rubric_continuation(
    current_question: dict[str, Any],
    item_no: int,
    last_qno: int,
    stripped: str,
    lines: list[tuple[int, int, str]],
    idx: int,
) -> bool:
    """Decide whether a numbered line inside active_target=='rubric' is a rubric item rather than a new question."""
    if item_no < last_qno:
        return True
    if _looks_like_next_question_ahead(lines, idx):
        return False
    if not _RUBRIC_SCORE_HINT_RE.search(stripped):
        return False
    if item_no == 1 and last_qno == 1:
        return True
    existing_rubric = current_question.get("rubric") or []
    if existing_rubric:
        prev_m = _QUESTION_RE.match(str(existing_rubric[-1]).strip())
        if prev_m and int(prev_m.group(1)) == item_no - 1:
            return True
    return False


def parse_paste_text(
    raw_source: str,
    *,
    subject_id: str = "general",
    entry: str = "paste",
    preset: str = "a4_1",
    show_binding_line: bool = False,
    source_id: str = "src_1",
) -> dict[str, Any]:
    """Parse Paste Protocol v1 text deterministically into a PaperDocument 1.0 candidate."""
    if not isinstance(raw_source, str):
        raise ValueError("待解析文本必须是字符串。")
    if entry not in ("paste", "clipboard", "api", "manual"):
        entry = "paste"

    lines = _line_spans(raw_source)
    title = ""
    explicit_minutes: int | None = None
    sections: list[dict[str, Any]] = []
    unparsed_blocks: list[dict[str, Any]] = []
    parse_warnings: list[dict[str, Any]] = []

    sec_seq = 0
    grp_seq = 0
    q_seq = 0
    part_seq = 0

    current_section: dict[str, Any] | None = None
    current_shared_group: dict[str, Any] | None = None
    current_question: dict[str, Any] | None = None
    current_q_fields: set[str] = set()
    answer_is_essay = False
    active_target: str | None = None  # "stem" | "subpart" | "option" | "answer" | "explanation" | "rubric" | "direction"
    last_entity_id: str | None = None
    pending_word_bank_line: str | None = None
    seen_q_numbers: list[int] = []

    def add_unparsed(start: int, end: int, reason: str) -> None:
        if end <= start:
            return
        raw_slice = raw_source[start:end]
        if not raw_slice:
            return
        unparsed_blocks.append(
            {
                "span": {"source_id": source_id, "start": start, "end": end},
                "raw": raw_slice,
                "after_id": last_entity_id,
                "reason": reason,
            }
        )

    def ensure_section() -> dict[str, Any]:
        nonlocal current_section, sec_seq, last_entity_id
        if current_section is None:
            sec_seq += 1
            current_section = {
                "id": f"sec_{sec_seq}",
                "title": "普通题组",
                "section_type": "general",
                "student_direction": "",
                "groups": [],
            }
            sections.append(current_section)
            last_entity_id = current_section["id"]
        return current_section

    def finalize_question() -> None:
        nonlocal current_question, current_q_fields, answer_is_essay, active_target, part_seq
        part_seq = finish_question(
            current_question, current_section, part_seq, source_id, parse_warnings, unparsed_blocks,
        )
        current_question = None
        current_q_fields = set()
        answer_is_essay = False
        active_target = None

    i = 0
    total_lines = len(lines)
    while i < total_lines:
        start, end, line = lines[i]
        # A second speaker belongs to the active dialogue, never to an answer or option.
        dialogue = (active_target == "stem" and current_question is not None
                    and current_question["stem"].lstrip().startswith(("—", "–"))
                    and line.lstrip().startswith(("—", "–"))
                    and any(c.isalnum() for c in line))
        sec_type_now = current_section["section_type"] if current_section else "general"
        indented_subpart = (
            line.startswith("  ")
            and active_target in ("stem", "subpart")
            and current_question is not None
            and sec_type_now not in _NON_SUBPART_SECTION_TYPES
            and "answer" not in current_q_fields
            and "explanation" not in current_q_fields
            and not current_question["rubric"]
            and not current_question["options"]
            and bool(_NUM_SUBPART_START_RE.match(line[2:].strip()))
        )
        soft_indented_cont = (
            active_target in ("answer", "explanation")
            and current_question is not None
            and line.startswith(" ")
            and not line.startswith("  ")
            and bool(line.strip())
            and not _SECTION_RE.match(line.strip())
            and not _ANSWER_RE.match(line.strip())
            and not _EXPLANATION_RE.match(line.strip())
            and not _RUBRIC_RE.match(line.strip())
            and not _QUESTION_RE.match(line.strip())
        )
        if (line.startswith("  ") or soft_indented_cont or dialogue) and active_target is not None and not indented_subpart:
            cont = line[2:] if line.startswith("  ") else (line.lstrip(" ") if soft_indented_cont else line)
            if active_target == "stem" and current_question is not None:
                current_question["stem"] = (
                    f"{current_question['stem']}\n{cont}" if current_question["stem"] else cont
                )
                current_question["span"]["end"] = end
            elif active_target == "subpart" and current_question is not None and current_question["subparts"]:
                part = current_question["subparts"][-1]
                cont_clean, cont_pts = (
                    _extract_inline_score(cont) if "points_value" not in part else (cont, None)
                )
                if cont_pts is not None:
                    part["points_value"] = cont_pts
                    cont = cont_clean
                part["stem"] = f"{part['stem']}\n{cont}" if part["stem"] else cont
                current_question["span"]["end"] = end
            elif active_target == "option" and current_question is not None and current_question["options"]:
                opt = current_question["options"][-1]
                opt["text"] = f"{opt['text']}\n{cont}" if opt["text"] else cont
                current_question["span"]["end"] = end
            elif active_target == "explanation" and current_question is not None:
                current_question["explanation"] = (
                    f"{current_question['explanation']}\n{cont}"
                    if current_question["explanation"]
                    else cont
                )
                current_question["span"]["end"] = end
            elif active_target == "answer" and current_question is not None:
                extra = _split_answers(cont)
                current_question["answers"].extend(extra)
                current_question["span"]["end"] = end
            elif active_target == "direction" and current_section is not None:
                current_section["student_direction"] = (
                    f"{current_section['student_direction']}\n{cont}"
                    if current_section["student_direction"]
                    else cont
                )
            i += 1
            continue

        stripped = line.strip()
        if not stripped:
            active_target = None
            i += 1
            continue

        if _FENCE_RE.match(stripped):
            active_target = None
            i += 1
            continue

        if _PAPER_END_RE.match(stripped):
            finalize_question()
            current_shared_group = None
            break

        # 1. Title
        m = _TITLE_RE.match(stripped)
        if m:
            if title and not sections:
                add_unparsed(start, end, "重复的标题行")
            elif sections:
                add_unparsed(start, end, "试卷正文中出现额外的标题行")
            else:
                title = m.group(1).strip()
            active_target = None
            i += 1
            continue

        # 1b. Duration line: 时长：N 分钟
        m = _MINUTES_RE.match(stripped)
        if m and not sections:
            parsed_min = int(m.group(1))
            if 0 < parsed_min <= 600 and explicit_minutes is None:
                explicit_minutes = parsed_min
            active_target = None
            i += 1
            continue

        # 2. Section header: 大题：显示名 | 类型 | 每题分
        m = _SECTION_RE.match(stripped)
        if m:
            finalize_question()
            current_shared_group = None
            raw_parts = [p.strip() for p in split_outside_math(m.group(1), "|", keep_empty=True)]
            sec_title = raw_parts[0] if raw_parts and raw_parts[0] else f"大题 {sec_seq + 1}"
            raw_type = raw_parts[1] if len(raw_parts) >= 2 else ""
            sec_type, known = _normalize_section_type(raw_type, sec_title)
            sec_seq += 1
            sec_obj: dict[str, Any] = {
                "id": f"sec_{sec_seq}",
                "title": sec_title,
                "section_type": sec_type,
                "student_direction": "",
                "groups": [],
            }
            if len(raw_parts) >= 3 and raw_parts[2]:
                try:
                    sm = _SECTION_SCORE_RE.match(raw_parts[2].strip())
                    score_val = float(sm.group(1) if sm else raw_parts[2])
                    if not math.isfinite(score_val) or score_val < 0:
                        raise ValueError("negative")
                    sec_obj["score_each"] = int(score_val) if score_val.is_integer() else score_val
                except ValueError:
                    add_unparsed(start, end, f"大题每题分值无法解析：{raw_parts[2]}")
            if not known:
                parse_warnings.append(
                    {
                        "level": "warning",
                        "code": "unknown_section_type",
                        "entity_id": sec_obj["id"],
                        "field": "section_type",
                        "message": f"未识别的大题题型“{sec_type}”，已保留标签，请人工确认。",
                    }
                )
            sections.append(sec_obj)
            current_section = sec_obj
            last_entity_id = sec_obj["id"]
            active_target = None
            i += 1
            continue

        # 3. Direction: 说明：
        m = _DIRECTION_RE.match(stripped)
        if m:
            sec = ensure_section()
            if sec["student_direction"]:
                add_unparsed(start, end, "重复的说明字段")
                active_target = None
            else:
                sec["student_direction"] = m.group(1).strip()
                active_target = "direction"
            i += 1
            continue

        # 4. Group end: 组结束
        if _GROUP_END_RE.match(stripped):
            finalize_question()
            if current_shared_group is None:
                add_unparsed(start, end, "多余的组结束标记")
            else:
                current_shared_group = None
            i += 1
            continue

        # 4b. Pre-passage word bank line: 备选词：...
        m = _WORD_BANK_LINE_RE.match(stripped)
        if m and current_question is None and current_shared_group is None:
            pending_word_bank_line = stripped
            active_target = None
            i += 1
            continue

        # 5. Passage block: 材料： ... 材料结束 (auto-closes on structural boundary if omitted)
        m = _PASSAGE_START_RE.match(stripped)
        if m:
            finalize_question()
            current_shared_group = None
            first_rest = m.group(1).strip()
            body_lines: list[str] = []
            if pending_word_bank_line:
                body_lines.append(pending_word_bank_line)
                pending_word_bank_line = None
            next_idx: int | None = None
            auto_closed = False
            inline_first = _PASSAGE_INLINE_END_RE.match(first_rest) if first_rest else None
            if inline_first:
                cleaned_first = re.sub(r"(?:\s*材料结束)+\s*$", "", first_rest).strip()
                if cleaned_first:
                    body_lines.append(cleaned_first)
                next_idx = i + 1
            else:
                if first_rest:
                    body_lines.append(first_rest)
                explicit_end_idx: int | None = None
                explicit_inline = False
                for k in range(i + 1, total_lines):
                    ks = lines[k][2].strip()
                    if _PASSAGE_END_RE.match(ks):
                        explicit_end_idx = k
                        break
                    if _PASSAGE_INLINE_END_RE.match(ks):
                        explicit_end_idx = k
                        explicit_inline = True
                        break
                    if _SECTION_RE.match(ks) or _GROUP_END_RE.match(ks):
                        break
                if explicit_end_idx is not None:
                    for k in range(i + 1, explicit_end_idx):
                        body_lines.append(lines[k][2])
                    if explicit_inline:
                        cleaned_end = re.sub(r"(?:\s*材料结束)+\s*$", "", lines[explicit_end_idx][2].rstrip()).strip()
                        if cleaned_end:
                            body_lines.append(cleaned_end)
                    next_idx = explicit_end_idx + 1
                else:
                    j = i + 1
                    while j < total_lines:
                        _, _, next_line = lines[j]
                        next_stripped = next_line.strip()
                        if (
                            _SECTION_RE.match(next_stripped)
                            or _GROUP_END_RE.match(next_stripped)
                            or _PAPER_END_RE.match(next_stripped)
                            or _QUESTION_RE.match(next_stripped)
                            or _ANSWER_RE.match(next_stripped)
                            or (re.match(r"^A\s*[.．、]", next_stripped) and has_upcoming_answer_line(lines, j))
                        ):
                            next_idx = j
                            auto_closed = True
                            break
                        body_lines.append(next_line)
                        j += 1
            if next_idx is None:
                eof_end = lines[-1][1]
                add_unparsed(start, eof_end, "材料未闭合（缺少“材料结束”标记）")
                break
            sec = ensure_section()
            grp_seq += 1
            passage_str = "\n".join(body_lines).strip()
            wb_items: list[str] = []
            for ln in body_lines:
                s_ln = ln.strip()
                if not s_ln:
                    continue
                m_wb = _WORD_BANK_LINE_RE.match(s_ln)
                if m_wb:
                    wb_items = extract_word_bank_items(m_wb.group(1))
                break
            grp_obj = {
                "id": f"grp_{grp_seq}",
                "passage_body": passage_str,
                "media": [],
                "questions": [],
            }
            if wb_items:
                grp_obj["word_bank"] = wb_items
            if auto_closed:
                parse_warnings.append(
                    {
                        "level": "warning",
                        "code": "passage_auto_closed",
                        "entity_id": grp_obj["id"],
                        "field": "passage_body",
                        "message": "检测到材料缺少「材料结束」标记，已在后续题号/协议边界自动闭合。",
                    }
                )
            sec["groups"].append(grp_obj)
            current_shared_group = grp_obj
            last_entity_id = grp_obj["id"]
            i = next_idx
            while i < total_lines and _PASSAGE_END_RE.match(lines[i][2].strip()):
                i += 1
            continue

        # Stray 材料结束
        if _PASSAGE_END_RE.match(stripped):
            add_unparsed(start, end, "未匹配“材料：”的游离“材料结束”标记")
            i += 1
            continue

        # 6. Question start: 1. / 1． / 1、
        m = _QUESTION_RE.match(stripped)
        if m:
            if active_target == "rubric" and current_question is not None:
                item_no = int(m.group(1))
                last_qno = seen_q_numbers[-1] if seen_q_numbers else 0
                if _is_numbered_rubric_continuation(current_question, item_no, last_qno, stripped, lines, i):
                    current_question["rubric"].append(stripped)
                    current_question["span"]["end"] = end
                    i += 1
                    continue
            maybe_opt = _OPTION_RE.match(m.group(2).strip()) if current_question is not None else None
            if maybe_opt and current_question is not None:
                opt_key = maybe_opt.group(1)
                opt_text = maybe_opt.group(2).strip()
                existing_keys = {o["key"] for o in current_question["options"]}
                if opt_key not in existing_keys:
                    current_question["options"].append({"key": opt_key, "text": opt_text})
                    current_question["span"]["end"] = end
                    active_target = "option"
                    i += 1
                    continue
            finalize_question()
            sec = ensure_section()
            orig_no = int(m.group(1))
            seen_q_numbers.append(orig_no)
            raw_body = m.group(2).strip()
            first_subpart_match = (
                re.match(r"^[（(]\s*1\s*[）)]\s*(.+)$", raw_body)
                if sec["section_type"] not in _NON_SUBPART_SECTION_TYPES
                else None
            )
            promote_first_subpart = bool(
                first_subpart_match and has_upcoming_next_subpart(lines, i)
            )
            if promote_first_subpart and first_subpart_match is not None:
                part_stem, part_pts = _extract_inline_score(first_subpart_match.group(1).strip())
                stem_text, inline_pts = "", None
            else:
                stem_text, inline_pts = _extract_inline_score(raw_body)
            if current_shared_group is not None:
                target_grp = current_shared_group
            else:
                grp_seq += 1
                target_grp = {
                    "id": f"grp_{grp_seq}",
                    "passage_body": "",
                    "media": [],
                    "questions": [],
                }
                sec["groups"].append(target_grp)
            q_seq += 1
            q_obj: dict[str, Any] = {
                "id": f"q_{q_seq}",
                "qtype": _default_qtype(sec["section_type"], False),
                "stem": stem_text,
                "options": [],
                "answers": [],
                "explanation": "",
                "subparts": [],
                "rubric": [],
                "media": [],
                "span": {"source_id": source_id, "start": start, "end": end},
            }
            if promote_first_subpart:
                part_seq += 1
                p_obj: dict[str, Any] = {
                    "id": f"part_{part_seq}",
                    "stem": part_stem,
                    "answers": [],
                    "media": [],
                }
                if part_pts is not None:
                    p_obj["points_value"] = part_pts
                q_obj["subparts"].append(p_obj)
            if inline_pts is not None:
                q_obj["points_value"] = inline_pts
            target_grp["questions"].append(q_obj)
            current_question = q_obj
            current_q_fields = set()
            last_entity_id = q_obj["id"]
            active_target = "subpart" if promote_first_subpart else "stem"
            i += 1
            continue

        # 7. Option line: A. ... H.
        m = _OPTION_RE.match(stripped)
        if m:
            if current_question is None and current_shared_group is not None and m.group(1) == "A" and has_upcoming_answer_line(lines, i):
                sec = ensure_section()
                q_seq += 1
                inferred_no = seen_q_numbers[-1] + 1 if seen_q_numbers else 1
                seen_q_numbers.append(inferred_no)
                q_obj = {
                    "id": f"q_{q_seq}",
                    "qtype": _default_qtype(sec["section_type"], True),
                    "stem": f"({inferred_no})____",
                    "options": [],
                    "answers": [],
                    "explanation": "",
                    "subparts": [],
                    "rubric": [],
                    "media": [],
                    "span": {"source_id": source_id, "start": start, "end": end},
                }
                current_shared_group["questions"].append(q_obj)
                current_question = q_obj
                current_q_fields = set()
                last_entity_id = q_obj["id"]
            if current_question is None:
                add_unparsed(start, end, "无归属的选项行")
                active_target = None
            else:
                opt_key = m.group(1)
                opt_text = m.group(2).strip()
                existing_opt = next((o for o in current_question["options"] if o["key"] == opt_key), None)
                if existing_opt is not None:
                    if _norm_opt_cmp(existing_opt["text"]) == _norm_opt_cmp(opt_text):
                        # Identical duplicate option copy: deduplicate cleanly
                        parse_warnings.append(
                            {
                                "level": "warning",
                                "code": "option_deduped",
                                "entity_id": current_question["id"],
                                "field": "options",
                                "message": f"题目 {current_question['id']} 存在重复且内容一致的选项 {opt_key}，已自动去重。",
                            }
                        )
                    else:
                        # Substantive conflict -> Fail-Closed
                        reason = f"题目 {current_question['id']} 存在冲突选项 {opt_key}（已有「{existing_opt['text'][:24]}」 vs 冲突「{opt_text[:24]}」）"
                        add_unparsed(start, end, reason)
                        parse_warnings.append(
                            {
                                "level": "error",
                                "code": "option_conflict",
                                "entity_id": current_question["id"],
                                "field": "options",
                                "message": f"{reason}，已阻断静默覆盖，请人工核对。",
                            }
                        )
                    active_target = None
                else:
                    current_question["options"].append({"key": opt_key, "text": opt_text})
                    current_question["span"]["end"] = end
                    active_target = "option"
            i += 1
            continue

        # 8. Points: 分值：
        m = _POINTS_RE.match(stripped)
        if m:
            if current_question is None:
                add_unparsed(start, end, "无归属的分值字段")
            elif "points" in current_q_fields:
                add_unparsed(start, end, "重复的分值字段")
            else:
                raw_pts = m.group(1).strip()
                try:
                    pts = float(raw_pts)
                    if not math.isfinite(pts) or pts < 0:
                        raise ValueError("negative")
                    current_question["points_value"] = int(pts) if pts.is_integer() else pts
                    current_q_fields.add("points")
                    current_question["span"]["end"] = end
                except ValueError:
                    add_unparsed(start, end, f"无法解析的分值：{raw_pts}")
            active_target = None
            i += 1
            continue

        # 9. Answer: 答案： / 参考范文：
        m = _ANSWER_RE.match(stripped)
        if m:
            allow_collapsed = (
                current_shared_group is not None
                and (current_question is None or not current_question["subparts"])
                and (current_section["section_type"] if current_section else "general")
                in ("cloze", "grammar", "word_bank", "task_reading", "translation")
            )
            collapsed = parse_collapsed_answers(m.group(1)) if allow_collapsed else []
            if len(collapsed) >= 2 and current_shared_group is not None:
                sec = ensure_section()
                if current_question is not None:
                    existing_idx = current_shared_group["questions"].index(current_question) if current_question in current_shared_group["questions"] else -1
                    synth: list[dict[str, Any]] = []
                    for num, ans in collapsed:
                        q_seq += 1
                        seen_q_numbers.append(num)
                        synth.append(
                            {
                                "id": f"q_{q_seq}",
                                "qtype": _default_qtype(sec["section_type"], False),
                                "stem": f"({num})____",
                                "options": [],
                                "answers": [ans],
                                "explanation": "",
                                "subparts": [],
                                "rubric": [],
                                "media": [],
                                "span": {"source_id": source_id, "start": start, "end": end},
                            }
                        )
                    if existing_idx >= 0:
                        current_shared_group["questions"][existing_idx:existing_idx] = synth
                    else:
                        current_shared_group["questions"].extend(synth)
                    last_entity_id = current_question["id"]
                    active_target = None
                else:
                    for num, ans in collapsed:
                        q_seq += 1
                        seen_q_numbers.append(num)
                        q_obj = {
                            "id": f"q_{q_seq}",
                            "qtype": _default_qtype(sec["section_type"], False),
                            "stem": f"({num})____",
                            "options": [],
                            "answers": [ans],
                            "explanation": "",
                            "subparts": [],
                            "rubric": [],
                            "media": [],
                            "span": {"source_id": source_id, "start": start, "end": end},
                        }
                        current_shared_group["questions"].append(q_obj)
                        current_question = q_obj
                        current_q_fields = {"answer"}
                        last_entity_id = q_obj["id"]
                    active_target = None
                i += 1
                continue
            if (
                current_question is None
                and current_section is not None
                and current_section["section_type"] == "writing"
                and current_section["student_direction"]
                and (
                    re.match(r"^(?:参考范文|范文)\s*[:：]", stripped)
                    or _QUESTION_RE.match(current_section["student_direction"].strip())
                )
            ):
                grp_seq += 1
                q_seq += 1
                q_obj = {
                    "id": f"q_{q_seq}",
                    "qtype": "writing",
                    "stem": current_section["student_direction"],
                    "options": [],
                    "answers": [m.group(1).strip()] if m.group(1).strip() else [],
                    "explanation": "",
                    "subparts": [],
                    "rubric": [],
                    "media": [],
                    "span": {"source_id": source_id, "start": start, "end": end},
                }
                current_section["student_direction"] = ""
                current_section["groups"].append({"id": f"grp_{grp_seq}", "passage_body": "", "media": [], "questions": [q_obj]})
                current_question = q_obj
                current_q_fields = {"answer"}
                last_entity_id = q_obj["id"]
                active_target = "answer"
                i += 1
                continue
            if current_question is None:
                add_unparsed(start, end, "无归属的答案字段")
                active_target = None
            elif (
                re.match(r"^(?:参考范文|范文)\s*[:：]", stripped)
                and (
                    "answer" not in current_q_fields
                    or not current_question["answers"]
                    or bool(re.match(r"^(?:评分(?:要点|标准|细则)|采分点)", str(current_question["answers"][0]).strip()))
                )
            ):
                essay_head = m.group(1).strip()
                current_question["answers"] = [essay_head] if essay_head else []
                current_q_fields.add("answer")
                answer_is_essay = True
                current_question["span"]["end"] = end
                active_target = "answer"
            elif (
                "answer" in current_q_fields
                and not m.group(1).strip()
                and current_question["answers"]
            ):
                current_question["span"]["end"] = end
                active_target = None
            elif (
                current_question["qtype"] == "writing"
                and "answer" not in current_q_fields
                and bool(re.match(r"^(?:评分(?:要点|标准|细则)|采分点)", m.group(1).strip()))
            ):
                val = m.group(1).strip()
                if not re.match(r"^(?:评分(?:要点|标准|细则)|采分点)(?:\s*[（(][^）)]*[）)])?\s*$", val):
                    current_question["rubric"].append(strip_rubric_prefix(val))
                current_question["span"]["end"] = end
                active_target = "rubric"
            elif (
                current_question["subparts"]
                and "answer" not in current_q_fields
                and not current_question["subparts"][-1]["answers"]
                and (
                    has_upcoming_subpart(lines, i)
                    or any(sp["answers"] for sp in current_question["subparts"][:-1])
                )
            ):
                current_question["subparts"][-1]["answers"] = _split_answers(m.group(1))
                current_question["span"]["end"] = end
                active_target = "subpart"
            elif "answer" in current_q_fields:
                add_unparsed(start, end, "重复的答案字段")
                active_target = None
            else:
                current_question["answers"] = _split_answers(m.group(1))
                current_q_fields.add("answer")
                current_question["span"]["end"] = end
                active_target = "answer"
            i += 1
            continue

        # 10. Explanation: 解析：
        m = _EXPLANATION_RE.match(stripped)
        if m:
            if current_question is None:
                add_unparsed(start, end, "无归属的解析字段")
                active_target = None
            elif "explanation" in current_q_fields:
                add_unparsed(start, end, "重复的解析字段")
                active_target = None
            else:
                current_question["explanation"] = m.group(1).strip()
                current_q_fields.add("explanation")
                current_question["span"]["end"] = end
                active_target = "explanation"
            i += 1
            continue

        # 10b. Rubric: 评分： / 评分标准： / 评分要点：
        m = _RUBRIC_RE.match(stripped)
        if m:
            if current_question is None:
                add_unparsed(start, end, "无归属的评分字段")
                active_target = None
            else:
                items = [strip_rubric_prefix(s) for s in split_outside_math(m.group(1), "|；;")]
                items = [s for s in items if s]
                current_question["rubric"].extend(items)
                current_question["span"]["end"] = end
                active_target = "rubric"
            i += 1
            continue

        # 10c. Image asset: 图：<64-hex sha256> | <alt>
        m = _IMAGE_RE.match(stripped)
        if m:
            asset_id = m.group(1)
            alt_text = (m.group(2) or "").strip() or "题图"
            img_item = {"type": "image", "asset_id": asset_id, "alt": alt_text}
            if current_question is not None:
                current_question["media"].append(img_item)
                current_question["span"]["end"] = end
            elif current_shared_group is not None:
                current_shared_group["media"].append(img_item)
            else:
                add_unparsed(start, end, "无归属的题图行")
            active_target = None
            i += 1
            continue

        # 10d. Subparts: (1) / （1） / ① ... inside a question stem (or multiline answer/explanation/rubric)
        m = _SUBPART_RE.match(stripped)
        if m and current_question is not None:
            if (
                "answer" not in current_q_fields
                and "explanation" not in current_q_fields
                and not current_question["rubric"]
                and not current_question["options"]
            ):
                part_seq += 1
                part_stem, part_pts = _extract_inline_score(m.group(3).strip())
                part_obj: dict[str, Any] = {
                    "id": f"part_{part_seq}",
                    "stem": part_stem,
                    "answers": [],
                    "media": [],
                }
                if part_pts is not None:
                    part_obj["points_value"] = part_pts
                current_question["subparts"].append(part_obj)
                current_question["span"]["end"] = end
                active_target = "subpart"
                i += 1
                continue
            if active_target == "answer":
                current_question["answers"].append(stripped)
                current_question["span"]["end"] = end
                i += 1
                continue
            if active_target == "explanation":
                current_question["explanation"] = (
                    f"{current_question['explanation']}\n{stripped}"
                    if current_question["explanation"]
                    else stripped
                )
                current_question["span"]["end"] = end
                i += 1
                continue
            if active_target == "rubric":
                current_question["rubric"].append(stripped)
                current_question["span"]["end"] = end
                i += 1
                continue

        # 10e. Unindented multiline essay answer / explanation continuation (order-independent)
        if (
            current_question is not None
            and active_target == "answer"
            and (current_question["qtype"] == "writing" or answer_is_essay)
            and not _NON_CONTINUATION_LINE_RE.match(stripped)
        ):
            if current_question["answers"]:
                current_question["answers"][-1] = f"{current_question['answers'][-1]}\n{stripped}"
            else:
                current_question["answers"].append(stripped)
            current_question["span"]["end"] = end
            i += 1
            continue

        if (
            current_question is not None
            and active_target == "explanation"
            and not _NON_CONTINUATION_LINE_RE.match(stripped)
        ):
            current_question["explanation"] = (
                f"{current_question['explanation']}\n{stripped}"
                if current_question["explanation"]
                else stripped
            )
            current_question["span"]["end"] = end
            i += 1
            continue

        # 10f. Unindented multiline stem / subpart continuation (e.g. experiment steps, data rows, "请回答：")
        if (
            current_question is not None
            and active_target in ("stem", "subpart")
            and "answer" not in current_q_fields
            and "explanation" not in current_q_fields
            and not current_question["rubric"]
            and not current_question["options"]
            and not _NON_CONTINUATION_LINE_RE.match(stripped)
        ):
            if active_target == "subpart" and current_question["subparts"]:
                part = current_question["subparts"][-1]
                cont_text = stripped
                if "points_value" not in part:
                    cont_clean, cont_pts = _extract_inline_score(cont_text)
                    if cont_pts is not None:
                        part["points_value"] = cont_pts
                        cont_text = cont_clean
                part["stem"] = f"{part['stem']}\n{cont_text}" if part["stem"] else cont_text
            else:
                cont_text = stripped
                if "points_value" not in current_question:
                    cont_clean, cont_pts = _extract_inline_score(cont_text)
                    if cont_pts is not None:
                        current_question["points_value"] = cont_pts
                        cont_text = cont_clean
                current_question["stem"] = (
                    f"{current_question['stem']}\n{cont_text}"
                    if current_question["stem"]
                    else cont_text
                )
            current_question["span"]["end"] = end
            i += 1
            continue

        # 11. Everything else is stray/ambiguous -> unparsed_blocks
        add_unparsed(start, end, "未识别的游离文本或歧义行")
        active_target = None
        i += 1

    finalize_question()

    return build_result(
        raw_source, title, sections, seen_q_numbers, parse_warnings, unparsed_blocks,
        subject_id, preset, show_binding_line, source_id, entry,
        explicit_minutes=explicit_minutes,
    )
