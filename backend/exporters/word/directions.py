"""Directions for render word."""
from __future__ import annotations

import re


def _norm_dup(text: str) -> str:
    return re.sub(r"[\s。，,；;：:、.．!?？！]+", "", str(text or "")).lower()


def _is_redundant_direction(direction: str, title: str, questions: list[dict]) -> bool:
    nd = _norm_dup(direction)
    if not nd:
        return True
    nt = _norm_dup(re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", str(title or "")))
    if nt and nd == nt:
        return True
    if len(questions) == 1:
        ns = _norm_dup(questions[0].get("stem") or "")
        if ns and (nd == ns or (min(len(nd), len(ns)) >= 12 and (ns in nd or nd in ns))):
            return True
    return False
