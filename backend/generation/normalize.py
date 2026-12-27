"""Normalize for structured."""
from __future__ import annotations

import re
from backend.generation.fields import field
from backend.docx_helpers import unescape_literal_newlines
from backend.text_parser import split_outside_math, strip_rubric_prefix


from backend.domain.slots import TOKEN as _INLINE_BLANK_TOKEN_RE


def _extract_cloze_answer_text(q: dict) -> str:
    """Resolve the exact answer word/phrase for a cloze question from its options + answer key."""
    if not isinstance(q, dict):
        return ""
    raw_ans = field(q.get("answer")).strip()
    if not raw_ans:
        return ""
    options = q.get("options") or []
    if isinstance(options, list) and options:
        key_clean = re.sub(r"[.．、)\]\s]+$", "", raw_ans.upper())
        if len(key_clean) == 1 and "A" <= key_clean <= "H":
            idx = ord(key_clean) - 65
            if 0 <= idx < len(options):
                opt_text = field(options[idx]).strip()
                opt_text = re.sub(r"^[A-H]\s*[.．、)\]]\s*", "", opt_text).strip()
                return opt_text
    if len(raw_ans) == 1 and "A" <= raw_ans.upper() <= "H":
        return ""
    return raw_ans


def _auto_blank_cloze_passage(passage_text: str, questions: list, sec_name: str, first: int = 1) -> tuple[str, list[str]]:
    """Deterministically replace unblanked cloze answer words with (k)____ in question order."""
    if not passage_text or not questions:
        return passage_text, []
    existing_nums = {
        int(m.group(1) or m.group(2) or m.group(3))
        for m in _INLINE_BLANK_TOKEN_RE.finditer(passage_text)
    }
    if len(existing_nums) >= len(questions):
        return passage_text, []

    updated = passage_text
    cursor = 0
    filled_slots: list[int] = []
    missing_slots: list[int] = []

    start = first if existing_nums and min(existing_nums) >= first else 1
    for idx, q in enumerate(questions):
        slot = idx + start
        if slot in existing_nums:
            m_exist = re.search(
                rf"(?:[（(]{slot}[)）]\s*[＿_]{{2,}}|[＿_]{{2,}}{slot}[＿_]{{2,}}|\[\[{slot}\]\])",
                updated[cursor:],
            )
            if m_exist:
                cursor += m_exist.end()
            continue

        ans_text = _extract_cloze_answer_text(q)
        if not ans_text:
            missing_slots.append(slot)
            continue

        parts = [re.escape(p) for p in re.split(r"\s+", ans_text) if p]
        if not parts:
            missing_slots.append(slot)
            continue
        core = r"\s+".join(parts)
        prefix = r"(?<![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", ans_text[0]) else ""
        suffix = r"(?![A-Za-z0-9_])" if re.match(r"[A-Za-z0-9_]", ans_text[-1]) else ""
        pat = f"{prefix}{core}{suffix}"

        # Collect existing inline blank spans so we never match inside them.
        blocked_spans = [m.span() for m in _INLINE_BLANK_TOKEN_RE.finditer(updated)]

        def _find_after_cursor(flags: int):
            limit = _INLINE_BLANK_TOKEN_RE.search(updated, cursor)
            for match in re.finditer(pat, updated, flags):
                if match.start() < cursor:
                    continue
                if any(not (match.end() <= bs or match.start() >= be) for bs, be in blocked_spans):
                    continue
                if not limit or match.end() <= limit.start():
                    return match
            return None

        hit = _find_after_cursor(0) or _find_after_cursor(re.IGNORECASE)
        if hit is None:
            missing_slots.append(slot)
            continue
        repl = f"({slot})____"
        updated = updated[: hit.start()] + repl + updated[hit.end() :]
        cursor = hit.start() + len(repl)
        filled_slots.append(slot)

    notes: list[str] = []
    if filled_slots:
        joined = "、".join(str(n) for n in filled_slots)
        notes.append(f"大题“{sec_name}”完形填空短文原缺内联空位，已按答案词自动挖空第 {joined} 题，请核对。")
    if missing_slots:
        joined = "、".join(str(n) for n in missing_slots)
        notes.append(f"大题“{sec_name}”完形填空短文仍缺少第 {joined} 题的内联空位，未能自动定位答案词，请人工核对。")
    return updated, notes


def _strip_passage_wrappers(passage):
    """Strip redundant outer 材料： / 材料结束 markers (standalone or trailing inline)."""
    text = unescape_literal_newlines(str(passage or "")).strip()
    lines = text.splitlines()
    while lines and re.match(r"^材料\s*[:：]\s*$", lines[0].strip()):
        lines.pop(0)
    if lines and re.match(r"^材料\s*[:：]\s*", lines[0].strip()):
        lines[0] = re.sub(r"^材料\s*[:：]\s*", "", lines[0].strip())
    while lines:
        tail = lines[-1].strip()
        if not tail or re.match(r"^材料结束\s*$", tail):
            lines.pop()
            continue
        cleaned = re.sub(r"\s*材料结束\s*$", "", tail)
        if cleaned != tail:
            if cleaned:
                lines[-1] = cleaned
            else:
                lines.pop()
            continue
        break
    return "\n".join(lines).strip()


def _unambiguous_rubric_sum(rubric_items: list[str]) -> float | None:
    """Return exact sum when every rubric item carries an unconditional score."""
    if not rubric_items:
        return None
    from backend.to_material import extract_explicit_line_score
    total = 0.0
    for item in rubric_items:
        cleaned = strip_rubric_prefix(item)
        val = extract_explicit_line_score(cleaned)
        if val is None:
            return None
        total += float(val)
    return round(total, 2) if total > 0 else None


def _parse_rubric_items(raw_rubric) -> list[str]:
    if isinstance(raw_rubric, list):
        items = [strip_rubric_prefix(field(r)) for r in raw_rubric]
    elif isinstance(raw_rubric, str) and raw_rubric.strip():
        items = [strip_rubric_prefix(s) for s in split_outside_math(raw_rubric, "|；;\n")]
    else:
        items = []
    return [s for s in items if s]


def _fmt_points(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


_TITLE_TYPE_ONLY_DENYLIST = frozenset({
    "选择题", "选择", "单选题", "单项选择题", "多选题",
    "判断题", "判断", "是非题", "正误题",
    "填空题", "填空", "计算题", "计算", "解答题", "解答",
    "简答题", "简答", "阅读理解", "阅读", "完形填空", "完形",
    "语法填空", "语填", "选词填空", "翻译", "写作", "书面表达",
    "作文", "看词写句", "任务型阅读", "综合", "练习", "测试", "试卷", "题目", "习题",
})


def _sanitize_paper_title(raw_title: str, first_section_name: str, raw_req: str, sections: list) -> str:
    """Reject pure question-type titles like '选择题' and synthesize a clean exam title instead."""
    t = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", str(raw_title or "").strip()).strip()
    if t and t not in _TITLE_TYPE_ONLY_DENYLIST and len(t) >= 3:
        return str(raw_title).strip()
    req = str(raw_req or "").strip()
    grade_m = re.search(r"(?:小学|初中|高中)?[一二三四五六七八九1-9]年级|(?:初|高)[一二三]|小学|初中|高中", req)
    subj_m = re.search(r"(语文|数学|英语|物理|化学|生物|科学|社会|历史|道法|地理)", req)
    if grade_m or subj_m:
        prefix = f"{grade_m.group(0) if grade_m else ''}{subj_m.group(0) if subj_m else ''}"
        return f"{prefix}综合练习卷"
    sec_cand = str(first_section_name or "").strip()
    sec_clean = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", sec_cand).strip()
    if sec_clean and sec_clean not in _TITLE_TYPE_ONLY_DENYLIST and len(sec_clean) >= 3:
        return sec_cand
    return "未命名练习"


def _estimate_unpack_minutes(sections: list) -> int:
    """Compute a sensible default exam duration (nearest 5 min) from unpacked JSON sections."""
    low = 0.0
    high = 0.0
    word_pat = re.compile(r"(\d{1,4})\s*(?:个?单词|词|words?|字)", re.I)
    for s in sections:
        if not isinstance(s, dict):
            continue
        st = str(s.get("type") or "general").strip().lower()
        sp = float(s.get("points") or 0)
        passage = str(s.get("passage") or "").strip()
        if passage and st in ("reading", "cloze", "grammar", "word_bank", "task_reading"):
            read_min = min(6.0, max(1.0, len(re.sub(r"\s+", "", passage)) / 280.0))
            low += read_min * 0.7
            high += read_min * 1.1
        for q in s.get("questions") or []:
            if not isinstance(q, dict):
                continue
            qp = float(q["points"]) if q.get("points") not in (None, "") else sp
            qstem = str(q.get("stem") or "")
            if st == "writing":
                wm = [int(v) for v in word_pat.findall(qstem)]
                wc = max(wm) if wm else 0
                if wc >= 400:
                    base = wc / 20.0
                    low += max(25.0, base)
                    high += max(30.0, base + 5.0)
                elif wc >= 150:
                    low += 12.0
                    high += 16.0
                elif wc >= 60:
                    low += 10.0
                    high += 14.0
                else:
                    low += 8.0
                    high += 12.0
            elif st in ("reading", "short_answer", "solution", "calculation", "task_reading") and not q.get("options"):
                eff = qp if qp > 0 else 4.0
                low += max(2.0, eff * 0.95)
                high += max(3.0, eff * 1.18)
            elif st == "translation":
                low += max(1.5, qp * 0.6 if qp > 0 else 2.0)
                high += max(2.5, qp * 0.9 if qp > 0 else 3.0)
            else:
                low += 0.8
                high += 1.2
    mid = (low + high) / 2.0 if high > 0 else 20.0
    return max(10, min(180, int(round(mid / 5.0) * 5)))


_CLASSICAL_BREAK_PUNCT_RE = re.compile(r"[，。；、！？：]")
_CLASSICAL_NOTE_RE = re.compile(r"[（(]\s*注\s*[:：]\s*原文[^）)]*断句\s*[）)]")


def _strip_classical_break_punctuation(passage_text: str, questions: list, sec_name: str) -> tuple[str, list[str]]:
    """Strip leaked sentence punctuation from classical Chinese break-line target spans in passage."""
    notes: list[str] = []
    if not passage_text or not questions:
        return passage_text, notes
    updated = passage_text
    for q in questions:
        if not isinstance(q, dict):
            continue
        stem = str(q.get("stem") or "")
        if "断句" not in stem:
            continue
        opts = q.get("options") or []
        if not isinstance(opts, list) or not any("/" in str(o) for o in opts):
            continue
        ans_letter = str(q.get("answer") or "").strip().upper()
        sample_opt = ""
        if len(ans_letter) == 1 and "A" <= ans_letter <= "Z":
            idx = ord(ans_letter) - ord("A")
            if 0 <= idx < len(opts):
                sample_opt = str(opts[idx])
        if "/" not in sample_opt:
            sample_opt = next((str(o) for o in opts if "/" in str(o)), "")
        plain_chars = re.sub(r"[\s/，。；、！？：:“”‘’《》〈〉（）()\"'·—…]+", "", sample_opt)
        if len(plain_chars) < 6:
            continue
        gap = r"[\s，。；、！？：:“”‘’《》〈〉（）()\"'·—…]*"
        pat = re.compile(gap.join(re.escape(ch) for ch in plain_chars))
        changed = False

        def _strip_span(m: re.Match) -> str:
            nonlocal changed
            seg = m.group(0)
            cleaned = _CLASSICAL_BREAK_PUNCT_RE.sub("", seg)
            if cleaned != seg:
                changed = True
            return cleaned

        updated = pat.sub(_strip_span, updated, count=1)
        if changed:
            notes.append(f"大题“{sec_name}”文言断句目标句在原文中含标点，已自动脱标点，请核对。")
        new_stem = _CLASSICAL_NOTE_RE.sub("", stem).rstrip()
        if new_stem != stem:
            q["stem"] = new_stem
    return updated, notes


def _infer_subjective_question_points(q: dict) -> float | None:
    """Infer explicit total points for a subjective question missing q.points."""
    r_sum = _unambiguous_rubric_sum(_parse_rubric_items(q.get("rubric")))
    if r_sum is not None and r_sum > 0:
        return r_sum
    expl = str(q.get("explanation") or "")
    ans_raw = q.get("answer")
    if isinstance(ans_raw, list):
        ans_text = "\n".join(str(x) for x in ans_raw)
    else:
        ans_text = str(ans_raw or "")
    for source in (expl, ans_text):
        totals = [float(v) for v in re.findall(r"(?:合计|共计?)\s*(\d+(?:\.\d+)?)\s*分", source)]
        if totals:
            cand = sum(totals)
            if cand > 0:
                return cand
    if ans_text:
        sub_totals = [float(v) for v in re.findall(r"[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[）)]", ans_text)]
        if len(sub_totals) >= 2:
            cand = sum(sub_totals)
            if cand > 0:
                return cand
    return None
