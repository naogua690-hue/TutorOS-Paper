"""Sections for text parser."""
from __future__ import annotations

import re
from backend.parsing.grammar import KNOWN_SECTION_TYPES, _SECTION_TYPE_ALIASES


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
