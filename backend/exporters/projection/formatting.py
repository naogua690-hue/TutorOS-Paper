"""Formatting for to material."""
from __future__ import annotations

import re
from backend.text_parser import split_outside_math
from decimal import Decimal
from typing import Any


_MATH_BRANCH_SUBJECTS = {"math", "physics", "chemistry", "zj_science"}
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
