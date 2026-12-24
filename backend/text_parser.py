"""Deterministic offline Paste Protocol v1 parser producing PaperDocument 1.0 candidates."""
from __future__ import annotations

import re
from typing import Any


KNOWN_SECTION_TYPES = {
    "choice",
    "true_false",
    "reading",
    "cloze",
    "grammar",
    "word_bank",
    "translation",
    "fill",
    "calculation",
    "short_answer",
    "solution",
    "writing",
    "task_reading",
    "general",
}

_SECTION_TYPE_ALIASES = {
    "选择": "choice",
    "选择题": "choice",
    "单项选择": "choice",
    "判断": "true_false",
    "判断题": "true_false",
    "是非": "true_false",
    "是非题": "true_false",
    "正误": "true_false",
    "正误判断": "true_false",
    "对错": "true_false",
    "对错题": "true_false",
    "true/false": "true_false",
    "true-false": "true_false",
    "true_false": "true_false",
    "t/f": "true_false",
    "tf": "true_false",
    "阅读": "reading",
    "阅读理解": "reading",
    "完形": "cloze",
    "完形填空": "cloze",
    "语法填空": "grammar",
    "语填": "grammar",
    "选词填空": "word_bank",
    "翻译": "translation",
    "填空": "fill",
    "填空题": "fill",
    "计算": "calculation",
    "计算题": "calculation",
    "简答": "short_answer",
    "简答题": "short_answer",
    "解答": "solution",
    "解答题": "solution",
    "写作": "writing",
    "书面表达": "writing",
    "作文": "writing",
    "短写作": "writing",
    "看词写句": "writing",
    "造句": "writing",
    "写句子": "writing",
    "句型转换": "short_answer",
    "改错": "short_answer",
    "短文改错": "short_answer",
    "任务型阅读": "task_reading",
    "综合": "general",
}

_TITLE_RE = re.compile(r"^标题\s*[:：]\s*(.*)$")
_SECTION_RE = re.compile(r"^大题\s*[:：]\s*(.*)$")
_DIRECTION_RE = re.compile(r"^说明\s*[:：]\s*(.*)$")
_PASSAGE_START_RE = re.compile(r"^材料\s*[:：]\s*(.*)$")
_PASSAGE_END_RE = re.compile(r"^材料结束\s*$")
_PASSAGE_INLINE_END_RE = re.compile(r"^(.*?)(?<!“)\s*材料结束\s*$")
_GROUP_END_RE = re.compile(r"^组结束\s*$")
_PAPER_END_RE = re.compile(r"^试卷结束\s*$")
_QUESTION_RE = re.compile(r"^(\d+)\s*[.．、]\s*(.*)$")
_OPTION_RE = re.compile(r"^([A-H])\s*[.．、]\s*(.*)$")
_POINTS_RE = re.compile(r"^分值\s*[:：]\s*(.*)$")
_ANSWER_RE = re.compile(r"^答案\s*[:：]\s*(.*)$")
_EXPLANATION_RE = re.compile(r"^解析\s*[:：]\s*(.*)$")
_RUBRIC_RE = re.compile(r"^(?:评分(?:标准|要点|细则)?)\s*[:：]\s*(.*)$")
_RUBRIC_LEADING_PREFIX_RE = re.compile(r"^(?:(?:评分(?:标准|要点|细则)?|采分点)\s*[:：]\s*)+")


def strip_rubric_prefix(text: str) -> str:
    """Strip one or more leading rubric labels such as '评分：' or '评分标准：'."""
    return _RUBRIC_LEADING_PREFIX_RE.sub("", str(text or "").strip()).strip()


def split_outside_math(text: str, seps: str = "|", *, keep_empty: bool = False) -> list[str]:
    """Split text on delimiters in `seps`, ignoring delimiters inside $...$ / $$...$$ or escaped with '\\'."""
    parts: list[str] = []
    buf: list[str] = []
    in_math: str | None = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt in ("$", "|") or (in_math is None and nxt in seps):
                buf.append(ch)
                buf.append(nxt)
                i += 2
                continue
        if ch == "$":
            if i + 1 < n and text[i + 1] == "$":
                if in_math == "$$":
                    in_math = None
                elif in_math is None:
                    in_math = "$$"
                buf.append("$$")
                i += 2
                continue
            if in_math == "$":
                in_math = None
            elif in_math is None:
                in_math = "$"
            buf.append("$")
            i += 1
            continue
        if in_math is None and ch in seps:
            token = "".join(buf)
            if keep_empty or token.strip():
                parts.append(token)
            buf = []
            i += 1
            if not keep_empty:
                while i < n and text[i] in seps:
                    i += 1
            continue
        buf.append(ch)
        i += 1
    token = "".join(buf)
    if keep_empty or token.strip():
        parts.append(token)
    return parts
_IMAGE_RE = re.compile(r"^图\s*[:：]\s*([a-f0-9]{64})(?:\s*\|\s*(.*))?$")
_FENCE_RE = re.compile(r"^```[a-zA-Z0-9_-]*\s*$")


def _split_answers(raw_val: str) -> list[str]:
    """Split multi-choice / multi-blank answers on unescaped '|', preserving '\\|' as literal '|'."""
    parts: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(raw_val)
    while i < n:
        ch = raw_val[i]
        if ch == "\\" and i + 1 < n and raw_val[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "|":
            token = "".join(buf).strip()
            if token:
                parts.append(token)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    token = "".join(buf).strip()
    if token:
        parts.append(token)
    return parts


def _line_spans(raw_source: str) -> list[tuple[int, int, str]]:
    """Return (start_cp, end_cp, line_without_eol) using exact Unicode code-point indices."""
    spans: list[tuple[int, int, str]] = []
    n = len(raw_source)
    pos = 0
    while pos < n:
        nl = raw_source.find("\n", pos)
        if nl == -1:
            end = n
            next_pos = n
        else:
            end = nl - 1 if (nl > pos and raw_source[nl - 1] == "\r") else nl
            next_pos = nl + 1
        spans.append((pos, end, raw_source[pos:end]))
        pos = next_pos
    return spans


def _normalize_section_type(raw_type: str, title: str) -> tuple[str, bool]:
    """Return (section_type, is_known)."""
    t = raw_type.strip()
    if not t:
        mapped = _SECTION_TYPE_ALIASES.get(title.strip())
        if mapped:
            return mapped, True
        return "general", True
    lower = t.lower()
    if lower in KNOWN_SECTION_TYPES:
        return lower, True
    if t in _SECTION_TYPE_ALIASES:
        return _SECTION_TYPE_ALIASES[t], True
    if lower in _SECTION_TYPE_ALIASES:
        return _SECTION_TYPE_ALIASES[lower], True
    return t, False


def _default_qtype(section_type: str, has_options: bool) -> str:
    if section_type == "true_false":
        return "true_false"
    if has_options:
        return "choice"
    mapping = {
        "reading": "short_answer",
        "cloze": "fill",
        "choice": "choice",
        "true_false": "true_false",
        "fill": "fill",
        "grammar": "fill",
        "word_bank": "fill",
        "calculation": "solution",
        "solution": "solution",
        "short_answer": "short_answer",
        "writing": "writing",
        "translation": "short_answer",
        "task_reading": "task_reading",
    }
    return mapping.get(section_type, "short_answer")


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
    sections: list[dict[str, Any]] = []
    unparsed_blocks: list[dict[str, Any]] = []
    parse_warnings: list[dict[str, Any]] = []

    sec_seq = 0
    grp_seq = 0
    q_seq = 0

    current_section: dict[str, Any] | None = None
    current_shared_group: dict[str, Any] | None = None
    current_question: dict[str, Any] | None = None
    current_q_fields: set[str] = set()
    active_target: str | None = None  # "stem" | "option" | "answer" | "explanation" | "direction"
    last_entity_id: str | None = None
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
        nonlocal current_question, current_q_fields, active_target
        if current_question is not None:
            from backend.print_rules import is_binary_tf_options, map_tf_answer_from_options
            sec_type = current_section["section_type"] if current_section else "general"
            opts = current_question["options"]
            if sec_type == "true_false" or is_binary_tf_options(opts):
                if is_binary_tf_options(opts):
                    current_question["answers"] = [
                        map_tf_answer_from_options(a, opts) for a in current_question["answers"]
                    ]
                    current_question["options"] = []
                current_question["qtype"] = "true_false"
            else:
                current_question["qtype"] = _default_qtype(sec_type, bool(opts))
        current_question = None
        current_q_fields = set()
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
        if (line.startswith("  ") or dialogue) and active_target is not None:
            cont = line[2:] if line.startswith("  ") else line
            if active_target == "stem" and current_question is not None:
                current_question["stem"] = (
                    f"{current_question['stem']}\n{cont}" if current_question["stem"] else cont
                )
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
                    score_val = float(raw_parts[2])
                    if score_val < 0:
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

        # 5. Passage block: 材料： ... 材料结束
        m = _PASSAGE_START_RE.match(stripped)
        if m:
            finalize_question()
            current_shared_group = None
            first_rest = m.group(1).strip()
            body_lines: list[str] = []
            close_idx: int | None = None
            inline_first = _PASSAGE_INLINE_END_RE.match(first_rest) if first_rest else None
            if inline_first:
                cleaned_first = re.sub(r"(?:\s*材料结束)+\s*$", "", first_rest).strip()
                if cleaned_first:
                    body_lines.append(cleaned_first)
                close_idx = i
            else:
                if first_rest:
                    body_lines.append(first_rest)
                j = i + 1
                while j < total_lines:
                    _, _, next_line = lines[j]
                    next_stripped = next_line.strip()
                    if _PASSAGE_END_RE.match(next_stripped):
                        close_idx = j
                        break
                    inline_end = _PASSAGE_INLINE_END_RE.match(next_stripped)
                    if inline_end:
                        cleaned_end = re.sub(r"(?:\s*材料结束)+\s*$", "", next_line.rstrip()).strip()
                        if cleaned_end:
                            body_lines.append(cleaned_end)
                        close_idx = j
                        break
                    body_lines.append(next_line)
                    j += 1
            if close_idx is None:
                # Unclosed passage: keep prior questions, send entire block from 材料： to EOF to unparsed_blocks
                eof_end = lines[-1][1]
                add_unparsed(start, eof_end, "材料未闭合（缺少“材料结束”标记）")
                break
            sec = ensure_section()
            grp_seq += 1
            grp_obj = {
                "id": f"grp_{grp_seq}",
                "passage_body": "\n".join(body_lines).strip(),
                "media": [],
                "questions": [],
            }
            sec["groups"].append(grp_obj)
            current_shared_group = grp_obj
            last_entity_id = grp_obj["id"]
            i = close_idx + 1
            # Consume an immediately following duplicate standalone 材料结束 line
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
            finalize_question()
            sec = ensure_section()
            orig_no = int(m.group(1))
            seen_q_numbers.append(orig_no)
            stem_text = m.group(2).strip()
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
            target_grp["questions"].append(q_obj)
            current_question = q_obj
            current_q_fields = set()
            last_entity_id = q_obj["id"]
            active_target = "stem"
            i += 1
            continue

        # 7. Option line: A. ... H.
        m = _OPTION_RE.match(stripped)
        if m:
            if current_question is None:
                add_unparsed(start, end, "无归属的选项行")
                active_target = None
            else:
                opt_key = m.group(1)
                opt_text = m.group(2).strip()
                existing_keys = {o["key"] for o in current_question["options"]}
                if opt_key in existing_keys:
                    add_unparsed(start, end, f"题目 {current_question['id']} 存在重复选项 {opt_key}")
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
                    if pts < 0:
                        raise ValueError("negative")
                    current_question["points_value"] = int(pts) if pts.is_integer() else pts
                    current_q_fields.add("points")
                    current_question["span"]["end"] = end
                except ValueError:
                    add_unparsed(start, end, f"无法解析的分值：{raw_pts}")
            active_target = None
            i += 1
            continue

        # 9. Answer: 答案：
        m = _ANSWER_RE.match(stripped)
        if m:
            if current_question is None:
                add_unparsed(start, end, "无归属的答案字段")
                active_target = None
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
            else:
                items = [strip_rubric_prefix(s) for s in split_outside_math(m.group(1), "|；;")]
                items = [s for s in items if s]
                current_question["rubric"].extend(items)
                current_question["span"]["end"] = end
            active_target = None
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

        # 11. Everything else is stray/ambiguous -> unparsed_blocks
        add_unparsed(start, end, "未识别的游离文本或歧义行")
        active_target = None
        i += 1

    finalize_question()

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
    detected_minutes = extract_duration_minutes(f"{title}\n{raw_head}")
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
