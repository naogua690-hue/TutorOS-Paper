"""Scores for draft check."""
from __future__ import annotations

from decimal import Decimal
from typing import Any


def effective_question_score(q: dict[str, Any], sec: dict[str, Any]) -> tuple[Decimal | None, str | None]:
    """Compute effective question points per 05-first-build.md precedence."""
    q_pts = q.get("points_value")
    sec_pts = sec.get("score_each")
    subparts = q.get("subparts") or []
    sub_vals = [p.get("points_value") for p in subparts if p.get("points_value") is not None]
    all_subs_have_pts = bool(subparts) and len(sub_vals) == len(subparts)
    sub_sum = sum((Decimal(str(v)) for v in sub_vals), Decimal("0")) if all_subs_have_pts else None

    warning: str | None = None
    if q_pts is not None:
        val = Decimal(str(q_pts))
        if sub_sum is not None and sub_sum != val:
            warning = f"题分（{val:g}）与分问分值之和（{sub_sum:g}）冲突，请核对。"
        return val, warning
    if sec_pts is not None:
        val = Decimal(str(sec_pts))
        if sub_sum is not None and sub_sum != val:
            warning = f"大题每题分（{val:g}）与分问分值之和（{sub_sum:g}）冲突，请核对。"
        return val, warning
    if sub_sum is not None:
        return sub_sum, None
    return None, "该题缺少分值（题分、大题每题分及分问分均未设置），请核对。"


def _num(d: Decimal) -> int | float:
    return int(d) if d == int(d) else float(d)
