"""Scoring for draft check."""
from __future__ import annotations

import re
from backend.quality.patterns import _OBJECTIVE_QTYPES, _OBJECTIVE_SEC_TYPES
from decimal import Decimal
from typing import Any


_SCORE_UNIT_EXCLUDE_FOLLOW = (
    r"(?!\s*(?:钟|秒|米|贝|之|母|子|别|析|类|解|布|数|值|段|步|量|式|行|句|问|点|层|离|散|割|界|歧|辨|明|裂|支|叉|担|享|配|摊|期|级|批|组|节|项|列|论|角))"
)
_EXPLICIT_TOTAL_RE = re.compile(
    rf"(?:共(?:计)?|合计|总计|总分(?:为)?|满分(?:为)?|本题(?:共|满)?|该题(?:共|满)?)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_CAP_AWARD_RE = re.compile(
    rf"(?:最多|至多|最高|封顶|上限(?:为)?|答(?:出|对)(?:任意|任选|其中)?[一二两三四五六七八九十\d]+(?:个|位|项)?(?:要点|[点条句处个方面])?)\s*(?:可?得|记|给|计|获)?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_UNIT_SCORE_RE = re.compile(
    rf"(?:每(?:个|一)?(?:点|条|句|处|空|项|问|小问|要点|步|例|词|方面|答(?:出|对)一[点条句处]))\s*(?:可?得|给|计|记)?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_DEDUCT_SCORE_RE = re.compile(
    rf"(?:扣|减|少得|失)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_PAREN_SCORE_RE = re.compile(
    rf"[（(\[【]\s*(?:[^）)\]】；;]*[，,]\s*)?(?:(?:可?得|给|计|占|共(?:计)?|满分(?:为)?|合计|总计)\s*)?(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
)
_AWARD_CLAUSE_RE = re.compile(
    rf"(?:答(?:出|对|到)|写出|列出|列式|写对|算对|正确|完整|给|计|赋|记|(?<![获赢未不少])得)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_ALT_CAP_HINT_RE = re.compile(r"任意|任选|任答|最多|至多|最高|封顶|上限|其中[一二两三四五六七八九十\d]+(?:要点|[点条句处个项方面])")
_INLINE_ALT_AWARD_RE = re.compile(
    rf"[；;，,。]\s*(?:(?:若|如果|或(?:者)?|如)[^；;。()（）]*?(?:也|亦|同样|均|都)?(?:可?得|给|计)|[^；;。()（）]*?(?:也|亦|同样)(?:可?得|给|计))\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_ADDITIVE_AWARD_RE = re.compile(r"(?:再|另|加|额外)(?:可?得|给|计)")
_WHOLE_QUESTION_TOTAL_RE = re.compile(
    rf"(?:总计|总分(?:为)?|满分(?:为)?|本题(?:共|满)?|该题(?:共|满)?)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_PARTIAL_CAP_RE = re.compile(
    rf"(?:只答|仅答|单答|只写|仅写|未结合|未说明|缺少|漏答|若只)[^，。；;\n]{{0,16}}(?:最多|至多|最高|不超过)\s*(?:可?得|给|计|获)?\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)


def _mask_inline_alt_awards(text: str) -> str:
    def _repl(match: re.Match[str]) -> str:
        seg = match.group(0)
        if _ADDITIVE_AWARD_RE.search(seg):
            return seg
        if not _MARK.search(text[:match.start()]):
            return seg
        return " " * len(seg)

    masked = _INLINE_ALT_AWARD_RE.sub(_repl, text)
    return _PARTIAL_CAP_RE.sub(lambda m: " " * len(m.group(0)), masked)
_STEM_SCORING_PROBLEM_RE = re.compile(r"(?:答对|答错|投中|投篮|比赛|得分|胜一?场|负一?场|平一?场).{0,10}\d+(?:\.\d+)?\s*分")
_RUBRIC_ITEM_SCORE_RE = re.compile(
    rf"(?:[（(\[【:：]\s*(?:[^）)\]】；;]*[，,]\s*)?(?:可?得|给|计|占)?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]?$|(?:^|[,，；;\s])(?:可?得|给|计|共)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}|(?<![获赢未不少])得\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}(?=\s*[，,。；;]|$))"
)


def _mask_spans(text: str, pattern: re.Pattern[str]) -> tuple[str, list[Decimal]]:
    vals: list[Decimal] = []

    def _repl(match: re.Match[str]) -> str:
        raw = next((g for g in match.groups() if g is not None), None)
        if raw is not None:
            vals.append(Decimal(raw))
        return " " * len(match.group(0))

    return pattern.sub(_repl, text), vals


_DIMENSION = r"内容|结构|语言|情感|主题|手法|表达效果|阅读效果"
_TWO_DIMENSIONS = re.compile(rf"从({_DIMENSION})(?:和|与|及|、)({_DIMENSION})(?:两|二|2)(?:个)?(?:方面|角度|层面)")
_DIMENSION_MARK = re.compile(
    rf"(?:^|[，,。；;：:\n+＋])({_DIMENSION})(?:或(?:{_DIMENSION}))?(?:方面|上)?"
    rf"[（(:：]?(\d+(?:\.\d+)?)分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)


def extra_scored_dimension(stem: str, text: str | None, points: Decimal) -> str | None:
    """Warn only for an explicit, complete allocation against a closed two-part task."""
    scope = _TWO_DIMENSIONS.search(re.sub(r"\s+", "", stem))
    if not scope or re.search(r"任选|任意|至少|还[要需]|另[外加]|加分", stem):
        return None
    asked = set(scope.groups())
    if not text or re.search(r"例如|示例|任选|任意|加分|不计分|不另|扣分", text):
        return None
    marks = _DIMENSION_MARK.findall(re.sub(r"[ \t　]", "", text))
    dimensions = {name for name, _ in marks}
    if (asked < dimensions and len(marks) == len(dimensions)
            and all(Decimal(v) > 0 for _, v in marks) and sum(Decimal(v) for _, v in marks) == points):
        return next(name for name, _ in marks if name not in asked)
    return None


def _is_scoring_check_eligible(q: dict[str, Any], sec_type: str) -> bool:
    if q.get("options"):
        return False
    qtype = (q.get("qtype") or "").strip().lower()
    st = (sec_type or "general").strip().lower()
    if qtype in _OBJECTIVE_QTYPES or st in _OBJECTIVE_SEC_TYPES:
        return False
    if st == "fill" and not q.get("rubric") and not q.get("subparts"):
        return False
    return True


_SUBPART_HEAD_CORE = (
    r"(?:第\s*[（(]?[一二三四五六七八九十\d]+[）)]?\s*小?问"
    r"|小?问\s*[（(]?[一二三四五六七八九十\d]+[）)]?)"
)
_NESTED_SUBPART_HEAD_RE = re.compile(
    rf"(?:^|[；;\n])\s*{_SUBPART_HEAD_CORE}\s*(?:[:：]?\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[:：]?"
    rf"|[（(\[【]\s*(?:共(?:计)?|满分(?:为)?)?\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]\s*[:：]?)"
)


def _extract_step_scores(text: str, *, allow_bare_award: bool) -> tuple[list[Decimal], list[Decimal], list[Decimal]]:
    """Return (explicit_totals, caps, step_scores) from one text field without double-counting."""
    # P2-05: mask parent subpart header totals ("第（1）问6分：..." / "小问1（4分）：...") when child step points follow.
    cleaned = _mask_inline_alt_awards(_NESTED_SUBPART_HEAD_RE.sub(" ", text))
    masked, explicit_totals = _mask_spans(cleaned, _EXPLICIT_TOTAL_RE)
    masked, caps = _mask_spans(masked, _CAP_AWARD_RE)
    masked, _ = _mask_spans(masked, _UNIT_SCORE_RE)
    masked, _ = _mask_spans(masked, _DEDUCT_SCORE_RE)
    masked, paren_scores = _mask_spans(masked, _PAREN_SCORE_RE)
    award_scores: list[Decimal] = []
    if allow_bare_award:
        _, award_scores = _mask_spans(masked, _AWARD_CLAUSE_RE)
    return explicit_totals, caps, paren_scores + award_scores


_INLINE_PAREN_SUBTOTAL_RE = re.compile(
    rf"[（(\[【][^）)\]】]*?(?:共(?:计)?|合计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
)
_SUBPART_NUM_MAP = {
    "一": "1", "二": "2", "三": "3", "四": "4", "五": "5",
    "六": "6", "七": "7", "八": "8", "九": "9", "十": "10",
}
_INLINE_SUBPART_HEAD_RE = re.compile(
    rf"^\s*(?:第\s*[（(]?([一二三四五六七八九十\d]+)[）)]?\s*小?问"
    rf"|小?问\s*[（(]?([一二三四五六七八九十\d]+)[）)]?)\s*"
    rf"(?:[:：]\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
    rf"|[（(\[【]\s*(?:共(?:计)?|满分(?:为)?)?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
    rf"|\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW})"
)
_ALT_SOLUTION_HEAD_RE = re.compile(
    r"^\s*((?:解?法|方法|思路|方案|途径)\s*[一二三四五六七八九十\d]+)\s*(?:[：:]|[（(])"
)
_SCORE_RANGE_RE = re.compile(rf"\d+(?:\.\d+)?\s*[-—–~～至]\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}")
_FULL_MARK_MENTION_RE = re.compile(rf"满分\s*(?:为)?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}")
_PARTIAL_TIER_RE = re.compile(
    rf"(?:答(?:出|对)|写(?:出|对)|列(?:出|对))(?:任意|任选|其中|至少|仅|只)?[一二两三四五六七八九十\d]+(?:个|项|点|条|句|处|阶段|方面|例|组)[^，。；;\n]{{0,12}}(?:可?得|给|计)\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_DOWNGRADED_PARTIAL_LINE_RE = re.compile(
    r"^\s*(?:(?:若|如|如果)?(?:只|仅)(?:笼统|简单|粗略|部分|片面)?(?:答|写|填|说明|写出|答出|提到|回答|列|罗列)"
    r"|(?:若|如|如果)?(?:笼统|简单|粗略|片面)(?:答|写|填|说明|写出|答出|概括|回答)"
    r"|(?:若|如|如果)?(?:少于|不足|未达|漏答|缺少|未结合|未说明)"
    r"|(?:答得?|表述|回答|说明)(?:不完整|不准确|不规范|不够完整|笼统|片面))"
)
_ZERO_CREDIT_LINE_RE = re.compile(r"不得分|不给分|不计分|计\s*0\s*分|得\s*0\s*分")


def _match_subpart_head(text: str) -> tuple[str, Decimal, int] | None:
    m = _INLINE_SUBPART_HEAD_RE.match(text)
    if not m:
        return None
    raw_id = m.group(1) or m.group(2)
    raw_val = m.group(3) or m.group(4) or m.group(5)
    if raw_id is None or raw_val is None:
        return None
    norm_id = _SUBPART_NUM_MAP.get(raw_id, raw_id)
    return norm_id, Decimal(raw_val), m.end()


_BAND = re.compile(
    r"^(?:第?[一二三四五六七八九十\d]+[类档等]|[A-E]档?)\s*[（(]\s*(\d+)"
    r"(?:\s*分?\s*[-—–~～至]\s*(\d+))?\s*分(以下|以上)?\s*[）)]"
)
_MARK = re.compile(rf"(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}")


def verified_rubric_scheme(lines: list[str], expected: Decimal) -> bool:
    """Verify alternative grades, nested subparts, or parallel equivalent solutions without adding them twice."""
    rows = [str(x).strip() for x in lines if str(x).strip()]
    if len(rows) < 2 or expected <= 0:
        return False
    bands = []
    components = []
    for row in rows:
        band = _BAND.match(row)
        if band:
            lo = Decimal(band[1])
            hi = Decimal(band[2] or band[1])
            if band[3] == "以下":
                lo = Decimal(0)
            if band[3] == "以上":
                hi = expected
            if lo > hi or hi > expected:
                return False
            bands.append((lo, hi))
            row = row[band.end():]
        components.extend(Decimal(n) for n in _MARK.findall(row))
    if bands:
        bands.sort()
        return (len(bands) >= 2 and bands[-1][1] == expected
                and all(a[1] <= b[0] <= a[1] + 1 for a, b in zip(bands, bands[1:]))
                and (not components or sum(components) == expected))

    # Each subquestion must reconcile internally as well as with the parent.
    # Merge repeated lines sharing the same subpart ID while rejecting conflicting totals.
    if _match_subpart_head(rows[0]):
        group_order: list[str] = []
        group_map: dict[str, tuple[Decimal, list[str]]] = {}
        current_sid: str | None = None
        for row in rows:
            head = _match_subpart_head(row)
            if head:
                sid, sval, end_pos = head
                if sid in group_map:
                    if group_map[sid][0] != sval:
                        return False
                    group_map[sid][1].append(row[end_pos:])
                else:
                    group_order.append(sid)
                    group_map[sid] = (sval, [row[end_pos:]])
                current_sid = sid
            elif current_sid is not None:
                group_map[current_sid][1].append(row)
        groups = [group_map[sid] for sid in group_order]
        if len(groups) < 2 or sum((g[0] for g in groups), Decimal("0")) != expected:
            return False
        for sub_total, body_rows in groups:
            body = "\n".join(body_rows)
            for fm in _FULL_MARK_MENTION_RE.findall(body):
                fm_val = Decimal(fm)
                if fm_val != sub_total and fm_val != expected:
                    return False
            # If a subpart contains tiered ranges, caps, deductions, unit scores, or inline alternatives,
            # trust its explicit subpart header total (already reconciled against expected).
            has_complex = bool(
                _SCORE_RANGE_RE.search(body)
                or _ALT_CAP_HINT_RE.search(body)
                or _PARTIAL_CAP_RE.search(body)
                or _PARTIAL_TIER_RE.search(body)
                or _DEDUCT_SCORE_RE.search(body)
                or _UNIT_SCORE_RE.search(body)
                or _INLINE_ALT_AWARD_RE.search(body)
                or _INLINE_PAREN_SUBTOTAL_RE.search(body)
                or _FULL_MARK_MENTION_RE.search(body)
                or re.search(rf"各\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}", body)
            )
            if not has_complex:
                marks = [Decimal(n) for n in _MARK.findall(body)]
                if marks and sum(marks, Decimal("0")) != sub_total:
                    return False
        return True

    # Parallel equivalent full-credit solution branches (e.g. "解法一：... / 解法二：...").
    if _ALT_SOLUTION_HEAD_RE.match(rows[0]):
        branch_order: list[str] = []
        branch_rows: dict[str, list[str]] = {}
        current_branch: str | None = None
        for row in rows:
            m_sol = _ALT_SOLUTION_HEAD_RE.match(row)
            if m_sol:
                label = re.sub(r"\s+", "", m_sol.group(1))
                if label not in branch_rows:
                    branch_order.append(label)
                    branch_rows[label] = []
                current_branch = label
                branch_rows[label].append(row[m_sol.end():])
            elif current_branch is not None:
                # Attach continuation lines with score marks to the current branch;
                # ignore trailing general instructions that carry no score marks.
                if _MARK.search(row):
                    branch_rows[current_branch].append(row)
        if len(branch_order) >= 2:
            for label in branch_order:
                branch_text = "\n".join(branch_rows[label])
                b_totals, b_caps, b_steps = _extract_step_scores(branch_text, allow_bare_award=True)
                b_ok = (
                    (bool(b_steps) and sum(b_steps, Decimal("0")) == expected)
                    or any(t == expected for t in b_totals)
                    or (bool(b_caps) and max(b_caps) == expected)
                )
                if not b_ok:
                    return False
            return True

    # Primary scoring items summing to expected + optional auxiliary lines
    # (downgraded partial-credit alternatives, zero-credit lines, or scoreless explanatory notes).
    primary_scores: list[Decimal] = []
    has_aux = False
    aux_valid = True
    for row in rows:
        marks = [Decimal(n) for n in _MARK.findall(row)]
        if not marks:
            has_aux = True
            continue
        if _ZERO_CREDIT_LINE_RE.search(row) and all(v == 0 for v in marks):
            has_aux = True
            continue
        if _DOWNGRADED_PARTIAL_LINE_RE.match(row) and not _ADDITIVE_AWARD_RE.search(row):
            if len(marks) == 1 and 0 < marks[0] < expected:
                has_aux = True
                continue
            aux_valid = False
            break
        cleaned_r = _mask_inline_alt_awards(row)
        m_r, r_tots = _mask_spans(cleaned_r, _EXPLICIT_TOTAL_RE)
        m_r, r_caps = _mask_spans(m_r, _CAP_AWARD_RE)
        m_r, _ = _mask_spans(m_r, _UNIT_SCORE_RE)
        m_r, _ = _mask_spans(m_r, _DEDUCT_SCORE_RE)
        _, r_scores = _mask_spans(m_r, _RUBRIC_ITEM_SCORE_RE)
        if not r_scores:
            _, r_scores = _mask_spans(m_r, _AWARD_CLAUSE_RE)
        if len(r_tots) == 1 and 0 < r_tots[0] <= expected and (not r_scores or ("每" in row and all(s <= r_tots[0] for s in r_scores))):
            primary_scores.append(r_tots[0])
        elif len(r_scores) == 1 and not r_tots and not r_caps and r_scores[0] > 0:
            primary_scores.append(r_scores[0])
        else:
            aux_valid = False
            break
    if aux_valid and has_aux and primary_scores and sum(primary_scores, Decimal("0")) == expected:
        return True

    # Full credit and explicitly partial alternatives, never arbitrary descending scores.
    awards = []
    for row in rows:
        values = _MARK.findall(row)
        if len(values) != 1:
            return False
        awards.append(Decimal(values[0]))
    return (awards[0] == expected and all(a < expected for a in awards[1:])
            and bool(re.search(r"全对|全部正确|完全正确|正确且|均正确|全答对", rows[0]))
            and all(re.search(r"部分|不全|但未|但有|漏答|只答|仅答|不完整|不正确|错误", r)
                    for r in rows[1:]))


def _check_scoring_text_consistency(
    *,
    expected: Decimal,
    stem: str,
    answers: list[str],
    explanation: str,
    rubric: list[str],
) -> str | None:
    """Return a concise non-blocking warning message when explicit scoring marks contradict expected points."""
    if expected <= 0:
        return None
    ans_text = "\n".join(str(a).strip() for a in answers if str(a).strip())
    expl_text = str(explanation or "").strip()
    rubric_items = [str(r).strip() for r in rubric if str(r).strip()]
    if verified_rubric_scheme(rubric_items, expected):
        rubric_items = []
    if not ans_text and not expl_text and not rubric_items:
        return None

    combined = "\n".join(p for p in (ans_text, expl_text, "\n".join(rubric_items)) if p)
    if "分" not in combined:
        return None

    is_scoring_problem = bool(_STEM_SCORING_PROBLEM_RE.search(stem or ""))
    has_alt_cap_hint = bool(_ALT_CAP_HINT_RE.search(combined))

    ans_totals, ans_caps, ans_steps = _extract_step_scores(ans_text, allow_bare_award=not is_scoring_problem)
    expl_totals, expl_caps, expl_steps = _extract_step_scores(expl_text, allow_bare_award=not is_scoring_problem)
    rub_totals: list[Decimal] = []
    rub_caps: list[Decimal] = []
    rub_item_scores: list[Decimal] = []
    rub_tagged_count = 0
    rub_item_effective_count = 0
    rub_item_effective_sum = Decimal("0")
    seen_subparts: dict[str, Decimal] = {}
    for idx, item in enumerate(rubric_items):
        m_head = _match_subpart_head(item)
        if m_head:
            sub_id, val, head_end = m_head
            if sub_id in seen_subparts:
                if seen_subparts[sub_id] != val:
                    return f"小问 {sub_id} 标注分值前后不一致（{seen_subparts[sub_id]:g} 分 vs {val:g} 分），请核对。"
                rub_tagged_count += 1
                rub_item_effective_count += 1
                continue
            seen_subparts[sub_id] = val
            rest = item[head_end:]
            next_head = _match_subpart_head(rubric_items[idx + 1]) if idx + 1 < len(rubric_items) else None
            next_is_cont = (idx + 1 < len(rubric_items)) and (next_head is None or next_head[0] == sub_id)
            if not next_is_cont:
                has_complex = bool(
                    _SCORE_RANGE_RE.search(rest)
                    or _ALT_CAP_HINT_RE.search(rest)
                    or _PARTIAL_CAP_RE.search(rest)
                    or _PARTIAL_TIER_RE.search(rest)
                    or _DEDUCT_SCORE_RE.search(rest)
                    or _UNIT_SCORE_RE.search(rest)
                    or _INLINE_ALT_AWARD_RE.search(rest)
                    or _INLINE_PAREN_SUBTOTAL_RE.search(rest)
                    or _FULL_MARK_MENTION_RE.search(rest)
                    or re.search(rf"各\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}", rest)
                )
                if not has_complex:
                    sub_marks = [Decimal(n) for n in _MARK.findall(rest)]
                    if sub_marks and sum(sub_marks, Decimal("0")) != val:
                        return f"小问评分细则分值合计（{sum(sub_marks, Decimal('0')):g} 分）与该小问标注分（{val:g} 分）不一致，请核对。"
            rub_tagged_count += 1
            rub_item_scores.append(val)
            rub_item_effective_count += 1
            rub_item_effective_sum += val
            continue
        masked_p, p_subs = _mask_spans(item, _INLINE_PAREN_SUBTOTAL_RE)
        if len(p_subs) == 1:
            val = p_subs[0]
            rub_tagged_count += 1
            rub_item_scores.append(val)
            rub_item_effective_count += 1
            rub_item_effective_sum += val
            continue
        cleaned_item = _mask_inline_alt_awards(item)
        masked, totals = _mask_spans(cleaned_item, _EXPLICIT_TOTAL_RE)
        masked, caps = _mask_spans(masked, _CAP_AWARD_RE)
        masked, _ = _mask_spans(masked, _UNIT_SCORE_RE)
        masked, _ = _mask_spans(masked, _DEDUCT_SCORE_RE)
        _, scores = _mask_spans(masked, _RUBRIC_ITEM_SCORE_RE)
        if (
            len(rubric_items) >= 2
            and len(totals) == 1
            and totals[0] < expected
            and not _WHOLE_QUESTION_TOTAL_RE.search(cleaned_item)
            and (not scores or sum(scores, Decimal("0")) == totals[0])
        ):
            val = totals[0]
            rub_caps.extend(caps)
            rub_tagged_count += 1
            rub_item_scores.append(val)
            rub_item_effective_count += 1
            rub_item_effective_sum += val + sum(caps, Decimal("0"))
            continue
        rub_totals.extend(totals)
        rub_caps.extend(caps)
        if scores:
            rub_tagged_count += 1
            rub_item_scores.extend(scores)
        if scores or caps:
            rub_item_effective_count += 1
            rub_item_effective_sum += sum(scores, Decimal("0")) + sum(caps, Decimal("0"))

    explicit_totals = rub_totals + expl_totals + ans_totals
    all_caps = rub_caps + expl_caps + ans_caps
    has_matching_total = any(t == expected for t in explicit_totals)
    has_matching_cap = bool(all_caps) and max(all_caps) == expected

    # 1. Explicit total statements ("共X分" / "满分X分" / "合计X分" / "本题X分")
    # Treat multiple subtotals whose sum equals expected (e.g. subpart subtotals in rubric, explanation, or answer) as consistent.
    rub_subtotals_match = len(rub_totals) >= 2 and sum(rub_totals, Decimal("0")) == expected
    expl_subtotals_match = len(expl_totals) >= 2 and sum(expl_totals, Decimal("0")) == expected
    ans_subtotals_match = len(ans_totals) >= 2 and sum(ans_totals, Decimal("0")) == expected
    all_subtotals_match = len(explicit_totals) >= 2 and sum(explicit_totals, Decimal("0")) == expected
    has_matching_total = (
        any(t == expected for t in explicit_totals)
        or rub_subtotals_match
        or expl_subtotals_match
        or ans_subtotals_match
        or all_subtotals_match
    )
    rub_combined_match = (
        len(rubric_items) >= 2
        and rub_item_effective_count == len(rubric_items)
        and rub_item_effective_sum == expected
    )
    checked_totals: list[Decimal] = []
    if not rub_subtotals_match:
        checked_totals.extend(rub_totals)
    if not expl_subtotals_match:
        checked_totals.extend(expl_totals)
    if not ans_subtotals_match:
        checked_totals.extend(ans_totals)
    if not all_subtotals_match:
        for total in checked_totals:
            if total != expected:
                return f"采分点标注总分（{total:g} 分）与题分（{expected:g} 分）不一致，请核对。"

    # 2. Explicit cap / tiered award statements ("最多得X分" / "答出任意2点得X分")
    if all_caps and not has_matching_total and not rub_combined_match and max(all_caps) != expected:
        return f"采分点标注最高得分（{max(all_caps):g} 分）与题分（{expected:g} 分）不一致，请核对。"

    # 3. Rubric item scores ("要点一（2分）" / "要点二（2分）")
    # Never let a matching total statement in explanation/answers (e.g. "本题满分10分")
    # mask an explicit rubric item sum contradiction (e.g. 6 + 6 = 12 != 10).
    rub_totals_exempt = rub_subtotals_match or rub_combined_match
    if rub_item_scores:
        rub_sum = sum(rub_item_scores, Decimal("0"))
        all_tagged = rub_tagged_count == len(rubric_items)
        if all_tagged and rub_sum != expected:
            capped_ok = rub_sum > expected and has_alt_cap_hint and (not all_caps or has_matching_cap)
            if not capped_ok and not rub_totals_exempt:
                return f"评分要点分值合计（{rub_sum:g} 分）与题分（{expected:g} 分）不一致，请核对。"
        elif not all_tagged and rub_sum > expected and not rub_totals_exempt:
            capped_ok = has_alt_cap_hint and (not all_caps or has_matching_cap)
            if not capped_ok:
                return f"评分要点已标注分值合计（{rub_sum:g} 分）超过题分（{expected:g} 分），请核对。"

    # 4. Stepwise / parenthetical award marks in explanation and answer (checked independently to avoid double-counting)
    if (
        has_matching_total
        or has_matching_cap
        or rub_combined_match
        or (rub_item_scores and sum(rub_item_scores, Decimal("0")) == expected)
    ):
        return None
    if is_scoring_problem:
        return None

    expl_sum = sum(expl_steps, Decimal("0")) if expl_steps else None
    if expl_sum is not None:
        if expl_sum != expected:
            return f"解析中标注的采分点分值合计（{expl_sum:g} 分）与题分（{expected:g} 分）不一致，请核对。"
        return None

    ans_sum = sum(ans_steps, Decimal("0")) if ans_steps else None
    if ans_sum is not None and ans_sum != expected:
        return f"参考答案中标注的采分点分值合计（{ans_sum:g} 分）与题分（{expected:g} 分）不一致，请核对。"

    return None
