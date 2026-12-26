"""Duplicates for draft check."""
from __future__ import annotations

from backend.print_rules import is_binary_tf_options
from backend.quality.patterns import (
    _LEADING_QNO_RE,
    _NUMBERED_PART_SEC_RE,
    _STEM_DUP_STRIP_RE,
    _SYNONYM_BASIC_SECTION_TITLES,
    _TRAILING_EMPTY_PARENS_RE,
)
from collections import Counter
from typing import Any


NEAR_DUP_THRESHOLD = 0.65


def stem_similarity(a: str, b: str) -> float:
    """Character bigram Dice coefficient (0..1) on already-normalized strings."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) < 2 or len(b) < 2:
        return 0.0
    bg_a = Counter(a[i : i + 2] for i in range(len(a) - 1))
    bg_b = Counter(b[i : i + 2] for i in range(len(b) - 1))
    overlap = sum((bg_a & bg_b).values())
    total = sum(bg_a.values()) + sum(bg_b.values())
    return (2.0 * overlap / total) if total > 0 else 0.0


def _question_dup_signature(stem: str, options: list[dict[str, Any]] | None) -> str:
    norm_stem = _normalize_stem_for_dup(stem)
    if not norm_stem or len(norm_stem) < 4 or norm_stem.isdigit():
        return ""
    if options and not is_binary_tf_options(options):
        norm_opts = sorted(
            o_norm for o_norm in (_normalize_stem_for_dup(o.get("text") or "") for o in options) if o_norm
        )
        if norm_opts:
            return f"{norm_stem}||{'|'.join(norm_opts)}"
    return norm_stem


def _section_has_shared_passage(sec: dict[str, Any]) -> bool:
    for grp in sec.get("groups", []):
        if (grp.get("passage_body") or "").strip():
            return True
        if grp.get("word_bank") or grp.get("task_options"):
            return True
    return False


def _basic_dup_section_key(norm_title: str, sec_type: str, has_passage: bool) -> str:
    if has_passage or not norm_title or _NUMBERED_PART_SEC_RE.search(norm_title):
        return ""
    if sec_type == "true_false":
        return "true_false"
    return _SYNONYM_BASIC_SECTION_TITLES.get(sec_type, {}).get(norm_title, "")


def _normalize_stem_for_dup(stem: str) -> str:
    t = _LEADING_QNO_RE.sub("", str(stem or ""))
    t = _TRAILING_EMPTY_PARENS_RE.sub("", t)
    return _STEM_DUP_STRIP_RE.sub("", t).lower()
