"""Rubric for to material."""
from __future__ import annotations

import re
from backend.draft_check import _SCORE_UNIT_EXCLUDE_FOLLOW
from backend.exporters.projection.formatting import _num
from decimal import Decimal


_SUBTOTAL_CLAUSE_RE = re.compile(
    rf"(?:[，,；;]\s*|[（(\[【]\s*)?(?:共(?:计)?|合计|总计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}(?:\s*[）)\]】])?\s*[。；;]?$"
)
_SUBTOTAL_INLINE_RE = re.compile(
    rf"[（(\[【]\s*(?:共(?:计)?|合计|总计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
    rf"|[，,；;]\s*(?:共(?:计)?|合计|总计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_RUBRIC_AMBIG_RE = re.compile(
    r"任意|任选|任答|最多|至多|最高|封顶|上限"
    r"|每(?:个|一)?(?:点|条|句|处|空|项|问|小问|要点|步|例|词|方面|答(?:出|对)一[点条句处])"
    r"|(?:扣|减|少得|失)\s*\d"
    r"|(?:总分(?:为)?|满分(?:为)?)\s*\d"
)
_EXPLICIT_RUBRIC_SCORE_RE = re.compile(
    rf"(?:(?<![获赢未不少])(?:可?得|给|计|占)|[（(\[【:：]\s*(?:可?得|给|计|占)?)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
    rf"|(?:^|[，,；;\s])(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*(?=[）)\]】。；;]|$)"
)


def _strip_subtotals(item: str) -> tuple[str, list[Decimal]]:
    """Strip inline/trailing subtotal clauses (e.g. '，共12分') and return (cleaned, subtotals)."""
    subs: list[Decimal] = []

    def _repl(m: re.Match[str]) -> str:
        raw = next((g for g in m.groups() if g is not None), None)
        if raw is not None:
            subs.append(Decimal(raw))
        return ""

    cleaned = _SUBTOTAL_INLINE_RE.sub(_repl, item)
    if cleaned == item:
        cleaned = _SUBTOTAL_CLAUSE_RE.sub(_repl, item)
    return cleaned.strip(), subs


_SUBPART_HEAD_SCORE_RE = re.compile(
    rf"^\s*(?:第\s*[（(]?[一二三四五六七八九十\d]+[）)]?\s*小?问|小?问\s*[（(]?[一二三四五六七八九十\d]+[）)]?)\s*"
    rf"(?:[:：]\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
    rf"|[（(\[【]\s*(?:共(?:计)?|满分(?:为)?)?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
    rf"|\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW})"
)
_PAREN_SUBTOTAL_RE = re.compile(
    rf"[（(\[【][^）)\]】]*?(?:共(?:计)?|合计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
)


def _match_subpart_head_score(item: str) -> Decimal | None:
    m = _SUBPART_HEAD_SCORE_RE.match(item)
    if not m:
        return None
    raw = next((g for g in m.groups() if g is not None), None)
    return Decimal(raw) if raw is not None else None


def extract_explicit_line_score(raw: str) -> Decimal | None:
    """Extract a single unambiguous per-item score from one rubric line, or None."""
    item = str(raw or "").strip()
    if not item:
        return None
    # 1) Leading explicit subpart total: "第（1）问6分：……" / "小问1（4分）：……"
    head_val = _match_subpart_head_score(item)
    if head_val is not None:
        return head_val if head_val > 0 else None
    # 2) Single parenthetical subtotal on a compound line: "……（各1分，共3分）"
    paren_subs = _PAREN_SUBTOTAL_RE.findall(item)
    if len(paren_subs) == 1:
        # Ensure there isn't a conflicting separate leading/outer subtotal
        val = Decimal(paren_subs[0])
        if val > 0:
            return val
    cleaned, subs = _strip_subtotals(item)
    if not cleaned:
        return None
    if _RUBRIC_AMBIG_RE.search(cleaned):
        # If the line explicitly states one subtotal (e.g. "各1分，共3分"), prefer that subtotal.
        if len(subs) == 1 and subs[0] > 0:
            return subs[0]
        return None
    if re.search(r"(?:共(?:计)?|合计|总计|小计)\s*\d", cleaned):
        return None
    matches = [next(g for g in m.groups() if g is not None) for m in _EXPLICIT_RUBRIC_SCORE_RE.finditer(cleaned)]
    if len(matches) == 1:
        val = Decimal(matches[0])
        return val if val > 0 else None
    if len(subs) == 1 and subs[0] > 0:
        return subs[0]
    return None


def _parse_explicit_rubric_points(rubric_lines: list[str], score_dec: Decimal) -> list[int | float] | None:
    """Return explicit per-item points when every rubric line carries one unambiguous score summing to score_dec."""
    if not rubric_lines or score_dec <= 0:
        return None
    parsed: list[Decimal] = []
    running_sub = Decimal("0")
    for raw in rubric_lines:
        item = str(raw or "").strip()
        if not item:
            return None
        head_val = _match_subpart_head_score(item)
        if head_val is not None:
            if head_val <= 0:
                return None
            parsed.append(head_val)
            running_sub = Decimal("0")
            continue
        paren_subs = _PAREN_SUBTOTAL_RE.findall(item)
        if len(paren_subs) == 1:
            val = Decimal(paren_subs[0])
            if val <= 0:
                return None
            parsed.append(val)
            running_sub = Decimal("0")
            continue
        cleaned, subtotals = _strip_subtotals(item)
        if not cleaned or _RUBRIC_AMBIG_RE.search(cleaned):
            if len(subtotals) == 1 and subtotals[0] > 0:
                parsed.append(subtotals[0])
                running_sub = Decimal("0")
                continue
            return None
        if re.search(r"(?:共(?:计)?|合计|总计|小计)\s*\d", cleaned):
            return None
        matches = [next(g for g in m.groups() if g is not None) for m in _EXPLICIT_RUBRIC_SCORE_RE.finditer(cleaned)]
        if len(matches) != 1:
            if len(subtotals) == 1 and subtotals[0] > 0:
                parsed.append(subtotals[0])
                running_sub = Decimal("0")
                continue
            return None
        val = Decimal(matches[0])
        if val <= 0:
            return None
        parsed.append(val)
        running_sub += val
        if subtotals:
            if any(st not in (running_sub, sum(parsed, Decimal("0")), score_dec) for st in subtotals):
                return None
            if running_sub in subtotals:
                running_sub = Decimal("0")
    if sum(parsed, Decimal("0")) != score_dec:
        return None
    return [_num(v) for v in parsed]
