"""Questions for text parser."""
from __future__ import annotations

import math
import re
from backend.parsing.delimiters import split_outside_math
from backend.parsing.grammar import (
    _COLLAPSED_ANS_ITEM_RE,
    _INLINE_SCORE_PREFIX_RE,
    _INLINE_SCORE_SUFFIX_RE,
)
from typing import Any


def _extract_inline_score(text: str) -> tuple[str, int | float | None]:
    """Extract leading or trailing per-question/subpart score like （本题6分） or (10分)."""
    s = text.strip()
    if not s:
        return s, None
    m = _INLINE_SCORE_PREFIX_RE.match(s)
    if m:
        val = float(m.group(1))
        if math.isfinite(val) and val > 0:
            rest = s[m.end():].strip()
            pts: int | float = int(val) if val.is_integer() else val
            return (rest if rest else s), pts
    m = _INLINE_SCORE_SUFFIX_RE.search(s)
    if m and not re.search(r"本题|共", m[0]):
        # A sequence of individually marked parts owns its last score too.
        _, parts = _split_inline_subparts(s)
        if any(_INLINE_SCORE_SUFFIX_RE.search(part) for part in parts[:-1]):
            return s, None
    if m:
        val = float(m.group(1))
        if math.isfinite(val) and val > 0:
            rest = s[:m.start()].strip()
            pts = int(val) if val.is_integer() else val
            return (rest if rest else s), pts
    return s, None


def parse_collapsed_answers(raw_val: str) -> list[tuple[int, str]]:
    parts = [s.strip() for s in split_outside_math(raw_val, "|｜;；") if s.strip()]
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


_INLINE_SUBPART_SPLIT_RE = re.compile(r"(?:^|(?<=[\s。：:；;？?！!\n])|(?<=分[）)\]】])|(?<=分\s[）)\]】]))[（(]\s*([1-9]\d?)\s*[）)]\s*")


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
