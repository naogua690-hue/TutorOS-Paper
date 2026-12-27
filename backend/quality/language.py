"""Language for draft check."""
from __future__ import annotations

import re
from backend.quality.patterns import (
    _ENGLISH_SCAFFOLD_LINE_RE,
    _ESSAY_GIVEN_SCAFFOLD_CLAIM_RE,
    _LEADING_QNO_RE,
    _PASSAGE_SLOT_AUX_SEC_TYPES,
    _PASSAGE_SLOT_SEC_TYPES,
    _PASSAGE_SLOT_STEM_RE,
    _WORD_BANK_HEADER_RE,
)
from typing import Any


def extract_group_word_bank(grp: dict[str, Any]) -> list[str]:
    """Return word bank items from grp['word_bank'] or fallback-parse from passage_body header."""
    existing = grp.get("word_bank")
    if isinstance(existing, list) and existing:
        return [str(w).strip() for w in existing if str(w).strip()]
    body = str(grp.get("passage_body") or "")
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        m = _WORD_BANK_HEADER_RE.match(s)
        if m:
            raw = m.group(1).strip()
            if re.search(r"[|｜,，、;；\u3000]", raw):
                parts = [p.strip() for p in re.split(r"[|｜,，、;；\u3000]+", raw) if p.strip()]
            else:
                parts = [p.strip() for p in raw.split() if p.strip()]
            return [re.sub(r"^(?:[A-Z]|\d{1,2})\s*[.．、)）]\s*", "", p).strip() for p in parts if p.strip()]
        break
    return []


def _is_passage_blank_placeholder_stem(stem: str, sec_type: str, has_passage: bool) -> bool:
    """Return True when stem is a short blank-slot placeholder inside a shared passage group."""
    if not has_passage:
        return False
    s = _LEADING_QNO_RE.sub("", str(stem or "")).strip()
    if not s:
        return True
    if sec_type in _PASSAGE_SLOT_SEC_TYPES:
        return len(s) <= 60 or bool(_PASSAGE_SLOT_STEM_RE.match(s))
    if sec_type in _PASSAGE_SLOT_AUX_SEC_TYPES:
        return len(s) <= 50 and bool(_PASSAGE_SLOT_STEM_RE.match(s))
    return False


def has_missing_english_essay_scaffold(stem: str, passage_body: str = "") -> bool:
    """Return True when an English writing prompt claims opening/closing is given but omits English scaffold."""
    combined = f"{stem or ''}\n{passage_body or ''}".strip()
    if not combined or not _ESSAY_GIVEN_SCAFFOLD_CLAIM_RE.search(combined):
        return False
    return not bool(_ENGLISH_SCAFFOLD_LINE_RE.search(combined))
