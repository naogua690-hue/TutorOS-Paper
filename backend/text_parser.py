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
_SUBPART_RE = re.compile(
    r"^(?:[（(]\s*(\d{1,2})\s*[）)]|([①②③④⑤⑥⑦⑧⑨⑩]))\s*[.．、:：]?\s*(.+)$"
)
_INLINE_SCORE_PREFIX_RE = re.compile(
    r"^[（(\[【]\s*(?:本题(?:共|满)?|本小题(?:共|满)?|分值\s*[:：]?)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]\s*"
)
_INLINE_SCORE_SUFFIX_RE = re.compile(
    r"\s*[（(\[【]\s*(?:本题(?:共|满)?|本小题(?:共|满)?|共|分值\s*[:：]?)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]\s*$"
)
_NON_CONTINUATION_LINE_RE = re.compile(
    r"^(?:图\s*[:：]|[一二三四五六七八九十]+[、.．]|[（(]?\s*每(?:小)?题\s*\d+(?:\.\d+)?\s*分\s*[）)]?[。；;]?$)"
)
_POINTS_RE = re.compile(r"^分值\s*[:：]\s*(.*)$")
_ANSWER_RE = re.compile(r"^(?:参考答案|参考范文|范文|答案)\s*[:：]\s*(.*)$")
_WORD_BANK_LINE_RE = re.compile(
    r"^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$",
    re.I,
)


def extract_word_bank_items(raw_items: str) -> list[str]:
    """Split a word-bank header payload into individual candidate words/phrases."""
    text = (raw_items or "").strip()
    if not text:
        return []
    if re.search(r"[|｜,，、;；\u3000]", text):
        parts = [p.strip() for p in re.split(r"[|｜,，、;；\u3000]+", text) if p.strip()]
    else:
        parts = [p.strip() for p in text.split() if p.strip()]
    cleaned: list[str] = []
    for p in parts:
        item = re.sub(r"^(?:[A-Z]|\d{1,2})\s*[.．、)）]\s*", "", p).strip()
        if item:
            cleaned.append(item)
    return cleaned
_SECTION_SCORE_RE = re.compile(r"^(?:每(?:小)?题\s*)?(\d+(?:\.\d+)?)\s*(?:分)?$")
_COLLAPSED_ANS_ITEM_RE = re.compile(r"^(\d+)\s*[.．、:：]\s*(.+)$")
_EXPLANATION_RE = re.compile(r"^解析\s*[:：]\s*(.*)$")
_RUBRIC_RE = re.compile(r"^(?:评分(?:标准|要点|细则)?)\s*[:：]\s*(.*)$")
_RUBRIC_LEADING_PREFIX_RE = re.compile(r"^(?:(?:评分(?:标准|要点|细则)?|采分点)\s*[:：]\s*)+")


def _extract_inline_score(text: str) -> tuple[str, int | float | None]:
    """Extract leading or trailing per-question/subpart score like （本题6分） or (10分)."""
    s = text.strip()
    if not s:
        return s, None
    m = _INLINE_SCORE_PREFIX_RE.match(s)
    if m:
        val = float(m.group(1))
        if val > 0:
            rest = s[m.end():].strip()
            pts: int | float = int(val) if val.is_integer() else val
            return (rest if rest else s), pts
    m = _INLINE_SCORE_SUFFIX_RE.search(s)
    if m:
        val = float(m.group(1))
        if val > 0:
            rest = s[:m.start()].strip()
            pts = int(val) if val.is_integer() else val
            return (rest if rest else s), pts
    return s, None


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
    title_norm = title.strip()
    if re.search(r"选词填空|方框选词", title_norm) and (not t or t in ("填空", "填空题", "fill")):
        return "word_bank", True
    if re.search(r"语法填空|语填", title_norm) and (not t or t in ("填空", "填空题", "fill")):
        return "grammar", True
    if re.search(r"任务型阅读|五选四", title_norm):
        return "task_reading", True
    if re.search(r"完形", title_norm) and (not t or t in ("选择", "选择题", "choice")):
        return "cloze", True
    if re.search(r"阅读理解", title_norm) and (not t or t in ("选择", "选择题", "choice")):
        return "reading", True
    if not t:
        mapped = _SECTION_TYPE_ALIASES.get(title_norm)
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
    part_seq = 0

    current_section: dict[str, Any] | None = None
    current_shared_group: dict[str, Any] | None = None
    current_question: dict[str, Any] | None = None
    current_q_fields: set[str] = set()
    active_target: str | None = None  # "stem" | "subpart" | "option" | "answer" | "explanation" | "rubric" | "direction"
    last_entity_id: str | None = None
    pending_word_bank_line: str | None = None
    seen_q_numbers: list[int] = []

    def parse_collapsed_answers(raw_val: str) -> list[tuple[int, str]]:
        parts = [s.strip() for s in re.split(r"[|｜;；]", raw_val) if s.strip()]
        if len(parts) < 2:
            return []
        out: list[tuple[int, str]] = []
        last_num = 0
        for part in parts:
            mm = _COLLAPSED_ANS_ITEM_RE.match(part)
            if mm:
                num = int(mm.group(1))
                last_num = num
                out.append((num, mm.group(2).strip()))
            elif last_num > 0:
                last_num += 1
                out.append((last_num, part))
        return out if len(out) >= 2 else []

    def has_upcoming_answer_line(from_idx: int) -> bool:
        checked = 0
        k = from_idx + 1
        while k < total_lines and checked < 6:
            s = lines[k][2].strip()
            k += 1
            if not s:
                continue
            checked += 1
            if _ANSWER_RE.match(s):
                return True
            if _SECTION_RE.match(s) or _GROUP_END_RE.match(s) or _PAPER_END_RE.match(s):
                return False
        return False

    def has_upcoming_subpart(from_idx: int) -> bool:
        k = from_idx + 1
        while k < total_lines:
            s = lines[k][2].strip()
            k += 1
            if not s:
                continue
            if _SUBPART_RE.match(s):
                return True
            if (
                _SECTION_RE.match(s)
                or _GROUP_END_RE.match(s)
                or _PAPER_END_RE.match(s)
                or _QUESTION_RE.match(s)
                or _EXPLANATION_RE.match(s)
                or _RUBRIC_RE.match(s)
            ):
                return False
            return False
        return False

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

    _NON_SUBPART_SECTION_TYPES = {"choice", "true_false", "cloze", "grammar", "word_bank", "writing"}
    _NUM_SUBPART_START_RE = re.compile(r"^[（(]\s*\d{1,2}\s*[）)]")
    _OPT_NORM_PREFIX_RE = re.compile(r"^\s*[A-H]\s*[.．、:：]\s*")
    _EMBEDDED_OPT_LINE_RE = re.compile(r"^\s*([A-H])\s*[.．、:：]\s*(.+?)\s*$")
    _INLINE_OPT_SEQ_RE = re.compile(r"(?:^|(?<=[\s）)？?。：:]))([A-H])\s*[.．、:：]\s*")

    def _norm_opt_cmp(text: str) -> str:
        import unicodedata
        s = unicodedata.normalize("NFKC", str(text or "")).strip()
        s = _OPT_NORM_PREFIX_RE.sub("", s).strip()
        return re.sub(r"\s+", "", s).lower()

    def _extract_stem_embedded_opts(stem: str) -> tuple[str, list[tuple[str, str]]]:
        raw = str(stem or "").replace("\r", "").strip()
        if not raw:
            return raw, []
        raw_lines = raw.splitlines()
        found: list[tuple[str, str]] = []
        cut = len(raw_lines)
        for idx in range(len(raw_lines) - 1, -1, -1):
            st = raw_lines[idx].strip()
            if not st:
                if found:
                    cut = idx
                continue
            mm = _EMBEDDED_OPT_LINE_RE.match(st)
            if mm:
                found.append((mm.group(1), mm.group(2).strip()))
                cut = idx
            else:
                break
        if len(found) >= 2:
            found.reverse()
            if [k for k, _ in found] == [chr(65 + k) for k in range(len(found))]:
                return "\n".join(raw_lines[:cut]).rstrip(), found
        matches = list(_INLINE_OPT_SEQ_RE.finditer(raw))
        if len(matches) >= 3:
            for start_i in range(len(matches) - 2, -1, -1):
                if matches[start_i].group(1) != "A":
                    continue
                seq = [matches[start_i]]
                for j in range(start_i + 1, len(matches)):
                    if matches[j].group(1) == chr(65 + len(seq)):
                        seq.append(matches[j])
                    else:
                        break
                if len(seq) >= 3:
                    prefix = raw[: seq[0].start()].rstrip()
                    parsed = [
                        (
                            m_item.group(1),
                            raw[m_item.end() : (seq[k + 1].start() if k + 1 < len(seq) else len(raw))].strip(),
                        )
                        for k, m_item in enumerate(seq)
                    ]
                    if all(t for _, t in parsed):
                        return prefix, parsed
        return raw, []

    def _remap_q_choice_refs(q_obj: dict[str, Any], mapping: dict[str, str]) -> None:
        if not mapping or all(k == v for k, v in mapping.items()):
            return
        new_answers = []
        for a in q_obj.get("answers") or []:
            s = str(a).strip()
            up = s.upper()
            if up in mapping:
                new_answers.append(mapping[up])
            elif up and all(ch in mapping for ch in up):
                new_answers.append("".join(sorted({mapping[ch] for ch in up})))
            else:
                new_answers.append(s)
        q_obj["answers"] = new_answers
        expl = q_obj.get("explanation") or ""
        if expl:
            from backend.print_rules import _remap_explanation_letters
            abcd_map = {k: v for k, v in mapping.items() if k in "ABCD"}
            if set(mapping.keys()) <= set("ABCD") and len(abcd_map) == 4 and all(v in "ABCD" for v in abcd_map.values()):
                q_obj["explanation"] = _remap_explanation_letters(expl, abcd_map)
            else:
                expl = re.sub(
                    r"((?:选项|故选|应选|所以选|因此选|本题选|正确答案[是为]|答案[是为]|排除|选择)\s*)([A-H])(?![A-Za-z0-9])",
                    lambda m: m.group(1) + mapping.get(m.group(2), m.group(2)),
                    expl,
                )
                expl = re.sub(
                    r"(?<![A-Za-z0-9])([A-H])(\s*(?:项|选项|正确|错误|不符|符合))",
                    lambda m: mapping.get(m.group(1), m.group(1)) + m.group(2),
                    expl,
                )
                q_obj["explanation"] = expl

    _INLINE_SUBPART_SPLIT_RE = re.compile(r"(?:^|(?<=[\s。：:；;？?！!\n]))[（(]\s*([1-9]\d?)\s*[）)]\s*")

    def _split_inline_subparts(stem: str) -> tuple[str, list[str]]:
        s = str(stem or "").strip()
        if not s:
            return s, []
        matches = list(_INLINE_SUBPART_SPLIT_RE.finditer(s))
        if len(matches) < 2:
            return s, []
        # Locate a contiguous sequence starting at (1), (2), ...
        for start_i in range(len(matches) - 1):
            if int(matches[start_i].group(1)) != 1:
                continue
            seq = [matches[start_i]]
            for j in range(start_i + 1, len(matches)):
                if int(matches[j].group(1)) == len(seq) + 1:
                    seq.append(matches[j])
                else:
                    break
            if len(seq) >= 2:
                lead = s[: seq[0].start()].rstrip()
                parts_out: list[str] = []
                for idx, m_item in enumerate(seq):
                    seg_end = seq[idx + 1].start() if idx + 1 < len(seq) else len(s)
                    body = s[m_item.end() : seg_end].strip()
                    if body:
                        parts_out.append(body)
                if len(parts_out) >= 2:
                    return lead, parts_out
        return s, []

    def finalize_question() -> None:
        nonlocal current_question, current_q_fields, active_target, part_seq
        if current_question is not None:
            from backend.print_rules import is_binary_tf_options, map_tf_answer_from_options
            sec_type = current_section["section_type"] if current_section else "general"
            opts = current_question["options"]
            # Reconcile embedded options in stem vs options list (dedup identical, Fail-Closed on conflict)
            if sec_type != "true_false" and current_question.get("stem"):
                stripped_stem, stem_opts = _extract_stem_embedded_opts(current_question["stem"])
                if stem_opts:
                    if not opts:
                        current_question["stem"] = stripped_stem
                        current_question["options"] = [{"key": k, "text": t} for k, t in stem_opts]
                        opts = current_question["options"]
                    else:
                        opt_map = {o["key"]: o["text"] for o in opts}
                        diffs = []
                        if len(stem_opts) != len(opts):
                            diffs.append("项数不一致")
                        for sk, st in stem_opts:
                            if sk not in opt_map or _norm_opt_cmp(st) != _norm_opt_cmp(opt_map[sk]):
                                diffs.append(sk)
                        if not diffs:
                            current_question["stem"] = stripped_stem
                            parse_warnings.append(
                                {
                                    "level": "warning",
                                    "code": "option_deduped",
                                    "entity_id": current_question["id"],
                                    "field": "options",
                                    "message": f"题目 {current_question['id']} 题干重复内嵌了与选项列表一致的选项，已自动去重。",
                                }
                            )
                        else:
                            q_span = current_question.get("span") or {"source_id": source_id, "start": 0, "end": 1}
                            reason = f"题目 {current_question['id']} 存在冲突选项（题干内嵌选项与选项列表冲突：{'/'.join(diffs[:4])}）"
                            unparsed_blocks.append(
                                {
                                    "span": dict(q_span),
                                    "raw": current_question["stem"],
                                    "after_id": current_question["id"],
                                    "reason": reason,
                                }
                            )
                            parse_warnings.append(
                                {
                                    "level": "error",
                                    "code": "option_conflict",
                                    "entity_id": current_question["id"],
                                    "field": "options",
                                    "message": f"{reason}，已阻断静默覆盖，请人工核对。",
                                }
                            )
            # Deduplicate extra duplicate-text options (e.g. >4 options containing duplicates) & remap answers/explanation
            if len(opts) > 4:
                norm_seen: dict[str, str] = {}
                deduped: list[dict[str, str]] = []
                key_map: dict[str, str] = {}
                for o in opts:
                    nt = _norm_opt_cmp(o["text"])
                    if nt and nt in norm_seen:
                        key_map[o["key"]] = norm_seen[nt]
                        continue
                    new_k = chr(65 + len(deduped))
                    deduped.append({"key": new_k, "text": o["text"]})
                    key_map[o["key"]] = new_k
                    if nt:
                        norm_seen[nt] = new_k
                if 2 <= len(deduped) < len(opts):
                    current_question["options"] = deduped
                    opts = deduped
                    _remap_q_choice_refs(current_question, key_map)
                    parse_warnings.append(
                        {
                            "level": "warning",
                            "code": "option_deduped",
                            "entity_id": current_question["id"],
                            "field": "options",
                            "message": f"题目 {current_question['id']} 存在重复选项，已自动去重并重映射答案与解析。",
                        }
                    )

            if (
                not current_question["subparts"]
                and not opts
                and sec_type not in _NON_SUBPART_SECTION_TYPES
                and current_question.get("stem")
            ):
                lead_stem, inline_parts = _split_inline_subparts(current_question["stem"])
                if inline_parts:
                    current_question["stem"] = lead_stem
                    for raw_pt in inline_parts:
                        part_seq += 1
                        p_clean, p_pts = _extract_inline_score(raw_pt)
                        p_obj: dict[str, Any] = {
                            "id": f"part_{part_seq}",
                            "stem": p_clean,
                            "answers": [],
                            "media": [],
                        }
                        if p_pts is not None:
                            p_obj["points_value"] = p_pts
                        current_question["subparts"].append(p_obj)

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
        if (line.startswith("  ") or dialogue) and active_target is not None and not indented_subpart:
            cont = line[2:] if line.startswith("  ") else line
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
                            or (re.match(r"^A\s*[.．、]", next_stripped) and has_upcoming_answer_line(j))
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
            stem_text, inline_pts = _extract_inline_score(m.group(2).strip())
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
            if inline_pts is not None:
                q_obj["points_value"] = inline_pts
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
            if current_question is None and current_shared_group is not None and m.group(1) == "A" and has_upcoming_answer_line(i):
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

        # 9. Answer: 答案： / 参考范文：
        m = _ANSWER_RE.match(stripped)
        if m:
            collapsed = parse_collapsed_answers(m.group(1))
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
                current_question["subparts"]
                and "answer" not in current_q_fields
                and not current_question["subparts"][-1]["answers"]
                and (
                    has_upcoming_subpart(i)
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

        # 10e. Unindented multiline stem / subpart continuation (e.g. experiment steps, data rows, "请回答：")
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
