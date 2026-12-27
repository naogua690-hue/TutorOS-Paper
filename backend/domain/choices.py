"""Choices for draft check."""
from __future__ import annotations

import re


_MULTI_KEY_SEP_RE = re.compile(r"[,，、\s]+")


def _is_valid_multi_choice_answer(ans: str, valid_keys: set[str]) -> bool:
    raw = ans.strip()
    if not raw or not valid_keys:
        return False
    compact = _MULTI_KEY_SEP_RE.sub("", raw)
    if len(compact) < 2:
        return False
    if all(len(k) == 1 for k in valid_keys):
        chars = list(compact)
        return all(ch in valid_keys for ch in chars) and len(set(chars)) == len(chars)
    parts = [p for p in _MULTI_KEY_SEP_RE.split(raw) if p]
    return len(parts) >= 2 and all(p in valid_keys for p in parts) and len(set(parts)) == len(parts)
