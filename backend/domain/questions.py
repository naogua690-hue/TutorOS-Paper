"""Questions for stem verifier."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any


_LEADING_QNO_RE = re.compile(r"^\s*(\d+)\s*[.．、)）]")
_CHOICE_SECTION_TYPES = frozenset({"choice", "reading", "cloze"})
_CHINESE_SUBJECT_IDS = frozenset({"chinese", "zj_chinese", "语文"})
_VALID_CHOICE_LETTERS = frozenset({"A", "B", "C", "D"})


def _to_decimal(val: Any) -> Decimal | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float, Decimal)):
        try:
            d = Decimal(str(val))
            return d if d >= 0 else None
        except InvalidOperation:
            return None
    if isinstance(val, str) and val.strip():
        try:
            d = Decimal(val.strip())
            return d if d >= 0 else None
        except InvalidOperation:
            return None
    return None


def _num(d: Decimal) -> int | float:
    return int(d) if d == d.to_integral_value() else float(d)


def _normalize_option_item(opt: Any, idx: int) -> tuple[str, str]:
    if isinstance(opt, dict):
        key = str(opt.get("key") or chr(65 + idx)).strip().upper().rstrip(".．、")
        text = str(opt.get("text") or "").strip()
        return key, text
    raw = str(opt or "").strip()
    m = re.match(r"^\s*([A-Ha-h])\s*[.．、:：]\s*(.*)$", raw)
    if m:
        return m.group(1).upper(), m.group(2).strip()
    return chr(65 + idx), raw


def _is_choice_question(q: dict[str, Any], sec_type: str, subject_id: str = "") -> bool:
    qtype = str(q.get("qtype") or "").strip().lower()
    if qtype in ("true_false", "tf") or sec_type == "true_false":
        return False
    if sec_type == "reading" and str(subject_id or "").strip().lower() in _CHINESE_SUBJECT_IDS:
        return qtype == "choice" or bool(q.get("options"))
    if qtype == "choice" or sec_type in _CHOICE_SECTION_TYPES:
        return True
    return False


def _iter_questions(paper_doc: dict[str, Any]):
    """Yield normalized question descriptors in document order."""
    seq = 0
    for sec_idx, sec in enumerate(paper_doc.get("sections") or []):
        sec_id = str(sec.get("id") or f"sec_{sec_idx + 1}")
        sec_title = str(sec.get("title") or f"大题 {sec_idx + 1}")
        sec_type = str(sec.get("section_type") or "general").strip().lower()
        score_each = _to_decimal(sec.get("score_each"))
        for grp_idx, grp in enumerate(sec.get("groups") or []):
            grp_id = str(grp.get("id") or f"{sec_id}_g_{grp_idx + 1}")
            grp_label = str(grp.get("label") or "")
            passage = str(grp.get("passage_body") or "")
            for q_idx, q in enumerate(grp.get("questions") or []):
                seq += 1
                qid = str(q.get("id") or f"{grp_id}_q_{q_idx + 1}")
                pts = _to_decimal(q.get("points_value"))
                if pts is None:
                    pts = _to_decimal(q.get("points"))
                if pts is None:
                    pts = score_each
                if pts is None:
                    parts = [_to_decimal(p.get("points_value")) for p in (q.get("subparts") or []) if isinstance(p, dict)]
                    if parts and None not in parts:
                        pts = sum(parts, Decimal("0"))
                explicit_no: int | None = None
                for k in ("original_number", "number", "question_no"):
                    v = q.get(k)
                    if isinstance(v, int) and not isinstance(v, bool):
                        explicit_no = v
                        break
                    if isinstance(v, str) and v.strip().isdigit():
                        explicit_no = int(v.strip())
                        break
                if explicit_no is None:
                    m_no = _LEADING_QNO_RE.match(str(q.get("stem") or ""))
                    if m_no:
                        explicit_no = int(m_no.group(1))
                yield {
                    "seq_no": seq,
                    "explicit_no": explicit_no,
                    "question_no": explicit_no if explicit_no is not None else seq,
                    "question_id": qid,
                    "section_id": sec_id,
                    "section_title": sec_title,
                    "section_type": sec_type,
                    "group_id": grp_id,
                    "group_label": grp_label,
                    "passage_body": passage,
                    "points": pts,
                    "question": q,
                    "group": grp,
                    "section": sec,
                }
