"""Per-version PaperDocument 1.0 issue checker and export preflight planner."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import re
from typing import Any, Callable

from backend.text_parser import KNOWN_SECTION_TYPES


# Allowed LaTeX commands across KaTeX / OMML / Typst round-trip subset
_KNOWN_TEX_COMMANDS = {
    "frac", "dfrac", "tfrac", "sqrt", "mathrm", "text", "textbf", "textit", "ce",
    "mathbb", "mathbf", "mathit", "mathcal",
    "left", "right", "cdot", "times", "div", "pm", "mp", "le", "leq", "ge", "geq",
    "ne", "neq", "approx", "equiv", "sim", "cong", "propto", "infty",
    "alpha", "beta", "gamma", "delta", "theta", "lambda", "mu", "pi", "rho", "sigma",
    "phi", "omega", "Delta", "Omega", "Sigma", "Pi", "Phi",
    "sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "lg", "lim", "max", "min",
    "sum", "prod", "int", "angle", "triangle", "perp", "parallel", "circ", "degree",
    "overline", "underline", "vec", "hat", "bar", "tilde", "dot",
    "begin", "end", "cases", "matrix", "pmatrix", "bmatrix", "aligned",
    "rightarrow", "leftarrow", "leftrightarrow", "Rightarrow", "Leftarrow", "Leftrightarrow",
    "uparrow", "downarrow", "to", "implies", "iff", "Longrightarrow", "Longleftarrow", "Longleftrightarrow",
    "xrightarrow", "xleftarrow",
    "rightleftharpoons", "longrightarrow", "in", "notin", "subset", "subseteq", "cup", "cap",
    "emptyset", "forall", "exists", "because", "therefore", "dots", "cdots", "ldots",
    "quad", "qquad", ",", ";", ":", "!", " ", "{", "}", "%", "$", "&", "#", "_", "\\",
}

_FORBIDDEN_TEX_MACROS = {"def", "gdef", "edef", "xdef", "newcommand", "renewcommand", "input", "include", "write18", "catcode"}
_LEAK_IN_STEM_RE = re.compile(r"(?:参考答案|标准答案|正确答案)\s*[:：]\s*\S+")

_OBJECTIVE_QTYPES = {"choice", "true_false"}
_OBJECTIVE_SEC_TYPES = {"choice", "true_false", "cloze", "grammar", "word_bank"}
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
    rf"[（(\[【]\s*(?:(?:可?得|给|计|占|共(?:计)?|满分(?:为)?|合计|总计)\s*)?(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
)
_AWARD_CLAUSE_RE = re.compile(
    rf"(?:答(?:出|对|到)|写出|列出|列式|写对|算对|正确|完整|给|计|赋|记|(?<![获赢未不少])得)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_ALT_CAP_HINT_RE = re.compile(r"任意|任选|任答|最多|至多|最高|封顶|上限|其中[一二两三四五六七八九十\d]+(?:要点|[点条句处个项方面])")
_STEM_SCORING_PROBLEM_RE = re.compile(r"(?:答对|答错|投中|投篮|比赛|得分|胜一?场|负一?场|平一?场).{0,10}\d+(?:\.\d+)?\s*分")
_RUBRIC_ITEM_SCORE_RE = re.compile(
    rf"(?:[（(\[【:：]\s*(?:可?得|给|计|占)?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]?$|(?:^|[,，；;\s])(?:可?得|给|计|共)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}|(?<![获赢未不少])得\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[。；;]?$)"
)


def check_math_syntax(text: str) -> list[str]:
    """Check inline $...$ / display $$...$$ pairing (respecting \\$) and unknown/macro commands."""
    if not text or ("$" not in text and "\\" not in text):
        return []
    errors: list[str] = []
    segments: list[str] = []
    i = 0
    n = len(text)
    in_math = 0  # 0 = none, 1 = $, 2 = $$
    seg_start = 0

    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] == "$":
            i += 2
            continue
        if ch == "$":
            is_double = i + 1 < n and text[i + 1] == "$"
            if in_math == 0:
                in_math = 2 if is_double else 1
                i += in_math
                seg_start = i
                continue
            if in_math == 2 and is_double:
                segments.append(text[seg_start:i])
                in_math = 0
                i += 2
                continue
            if in_math == 1 and not is_double:
                segments.append(text[seg_start:i])
                in_math = 0
                i += 1
                continue
            # Mismatched $ vs $$
            errors.append("公式定界符 $ 与 $$ 不配对")
            in_math = 0
            i += 2 if is_double else 1
            continue
        i += 1

    if in_math != 0:
        delim = "$$" if in_math == 2 else "$"
        errors.append(f"公式定界符 {delim} 未闭合")

    for seg in segments:
        # Check balanced braces inside math
        depth = 0
        j = 0
        while j < len(seg):
            if seg[j] == "\\" and j + 1 < len(seg):
                j += 2
                continue
            if seg[j] == "{":
                depth += 1
            elif seg[j] == "}":
                depth -= 1
                if depth < 0:
                    errors.append("公式中存在多余的右花括号 '}'")
                    break
            j += 1
        if depth > 0:
            errors.append("公式中存在未闭合的左花括号 '{'")

        # Check commands
        for m in re.finditer(r"\\([A-Za-z]+)", seg):
            cmd = m.group(1)
            if cmd in _FORBIDDEN_TEX_MACROS:
                errors.append(f"禁止执行的宏命令 \\{cmd}")
            elif cmd not in _KNOWN_TEX_COMMANDS:
                errors.append(f"未知的公式命令 \\{cmd}")
    return errors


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


def _mask_spans(text: str, pattern: re.Pattern[str]) -> tuple[str, list[Decimal]]:
    vals: list[Decimal] = []

    def _repl(match: re.Match[str]) -> str:
        raw = next((g for g in match.groups() if g is not None), None)
        if raw is not None:
            vals.append(Decimal(raw))
        return " " * len(match.group(0))

    return pattern.sub(_repl, text), vals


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


def _extract_step_scores(text: str, *, allow_bare_award: bool) -> tuple[list[Decimal], list[Decimal], list[Decimal]]:
    """Return (explicit_totals, caps, step_scores) from one text field without double-counting."""
    masked, explicit_totals = _mask_spans(text, _EXPLICIT_TOTAL_RE)
    masked, caps = _mask_spans(masked, _CAP_AWARD_RE)
    masked, _ = _mask_spans(masked, _UNIT_SCORE_RE)
    masked, _ = _mask_spans(masked, _DEDUCT_SCORE_RE)
    masked, paren_scores = _mask_spans(masked, _PAREN_SCORE_RE)
    award_scores: list[Decimal] = []
    if allow_bare_award:
        _, award_scores = _mask_spans(masked, _AWARD_CLAUSE_RE)
    return explicit_totals, caps, paren_scores + award_scores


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
    for item in rubric_items:
        masked, totals = _mask_spans(item, _EXPLICIT_TOTAL_RE)
        masked, caps = _mask_spans(masked, _CAP_AWARD_RE)
        masked, _ = _mask_spans(masked, _UNIT_SCORE_RE)
        masked, _ = _mask_spans(masked, _DEDUCT_SCORE_RE)
        rub_totals.extend(totals)
        rub_caps.extend(caps)
        _, scores = _mask_spans(masked, _RUBRIC_ITEM_SCORE_RE)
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
    # Treat multiple rubric totals whose sum equals expected (e.g. subpart subtotals) as consistent.
    rub_subtotals_match = (
        len(rub_totals) >= 2
        and sum(rub_totals, Decimal("0")) == expected
    )
    rub_combined_match = (
        len(rubric_items) >= 2
        and rub_item_effective_count == len(rubric_items)
        and rub_item_effective_sum == expected
    )
    checked_totals = (expl_totals + ans_totals) if rub_subtotals_match else explicit_totals
    for total in checked_totals:
        if total != expected:
            return f"采分点标注总分（{total:g} 分）与题分（{expected:g} 分）不一致，请核对。"

    # 2. Explicit cap / tiered award statements ("最多得X分" / "答出任意2点得X分")
    if all_caps and not has_matching_total and not rub_subtotals_match and not rub_combined_match and max(all_caps) != expected:
        return f"采分点标注最高得分（{max(all_caps):g} 分）与题分（{expected:g} 分）不一致，请核对。"

    # 3. Rubric item scores ("要点一（2分）" / "要点二（2分）")
    if rub_item_scores:
        rub_sum = sum(rub_item_scores, Decimal("0"))
        all_tagged = rub_tagged_count == len(rubric_items)
        if all_tagged and rub_sum != expected:
            capped_ok = rub_sum > expected and has_alt_cap_hint and (not all_caps or has_matching_cap)
            if not capped_ok and not has_matching_total:
                return f"评分要点分值合计（{rub_sum:g} 分）与题分（{expected:g} 分）不一致，请核对。"
        elif not all_tagged and rub_sum > expected and not has_matching_total:
            capped_ok = has_alt_cap_hint and (not all_caps or has_matching_cap)
            if not capped_ok:
                return f"评分要点已标注分值合计（{rub_sum:g} 分）超过题分（{expected:g} 分），请核对。"

    # 4. Stepwise / parenthetical award marks in explanation and answer (checked independently to avoid double-counting)
    if has_matching_total or has_matching_cap or rub_combined_match or (rub_item_scores and sum(rub_item_scores, Decimal("0")) == expected):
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


def check_paper(
    doc: dict[str, Any],
    *,
    has_asset: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Compute per-version errors and warnings without trusting any imported checks."""
    issues: list[dict[str, Any]] = []
    q_no = 0
    total_score = Decimal("0")

    def add_issue(
        level: str,
        code: str,
        entity_id: str,
        field: str,
        message: str,
        question_no: int | None = None,
        group_id: str | None = None,
    ) -> None:
        item: dict[str, Any] = {
            "level": level,
            "code": code,
            "entity_id": entity_id,
            "field": field,
            "message": message,
        }
        if question_no is not None:
            item["question_no"] = question_no
        if group_id is not None:
            item["group_id"] = group_id
        issues.append(item)

    if doc.get("unparsed_blocks"):
        for idx, ub in enumerate(doc["unparsed_blocks"]):
            add_issue(
                "warning",
                "unparsed_block",
                ub.get("after_id") or f"unparsed_{idx}",
                "unparsed_blocks",
                f"存在未归位原文（{ub.get('reason', '未识别')}），不会进入正式试卷。",
            )

    for sec in doc.get("sections", []):
        sec_id = sec["id"]
        sec_type = sec.get("section_type", "general")
        if sec_type not in KNOWN_SECTION_TYPES:
            add_issue(
                "warning",
                "unknown_section_type",
                sec_id,
                "section_type",
                f"未识别的大题题型“{sec_type}”，请确认。",
            )

        for grp in sec.get("groups", []):
            grp_id = grp["id"]
            passage = grp.get("passage_body") or ""
            for err_msg in check_math_syntax(passage):
                add_issue("error", "broken_math", grp_id, "passage_body", f"共享材料公式异常：{err_msg}", group_id=grp_id)

            for m_idx, media in enumerate(grp.get("media", [])):
                if media.get("type") == "image":
                    aid = media.get("asset_id", "")
                    if has_asset is not None and not has_asset(aid):
                        add_issue("error", "missing_image", grp_id, f"media[{m_idx}]", f"共享材料缺图（资产 {aid[:12]} 不存在）。", group_id=grp_id)
                elif media.get("type") == "table":
                    rows = media.get("rows") or []
                    if not rows or any(len(r) != len(rows[0]) for r in rows):
                        add_issue("error", "invalid_table", grp_id, f"media[{m_idx}]", "共享材料表格行列不齐。", group_id=grp_id)

            for q in grp.get("questions", []):
                q_no += 1
                qid = q["id"]
                stem = (q.get("stem") or "").strip()
                options = q.get("options") or []
                answers = q.get("answers") or []
                subparts = q.get("subparts") or []

                # Stem required unless passage-based cloze/grammar/word_bank blank
                if not stem and not (passage and sec_type in ("cloze", "grammar", "word_bank", "translation")):
                    add_issue("error", "missing_stem", qid, "stem", f"第 {q_no} 题缺题干", q_no, grp_id)

                # Definite leakage in student-visible stem
                if _LEAK_IN_STEM_RE.search(stem):
                    add_issue("error", "answer_leak", qid, "stem", f"第 {q_no} 题题干疑似直接泄露答案", q_no, grp_id)

                # Missing answer check (parent or all subparts)
                if not answers:
                    if subparts:
                        if any(not (p.get("answers") or []) for p in subparts):
                            add_issue("error", "missing_answer", qid, "answers", f"第 {q_no} 题缺答案", q_no, grp_id)
                    else:
                        add_issue("error", "missing_answer", qid, "answers", f"第 {q_no} 题缺答案", q_no, grp_id)

                # Options checks
                if options:
                    keys = [o["key"] for o in options]
                    if len(keys) != len(set(keys)):
                        add_issue("error", "duplicate_option_key", qid, "options", f"第 {q_no} 题选项字母重复", q_no, grp_id)
                    for o in options:
                        if not (o.get("text") or "").strip():
                            add_issue("error", "empty_option", qid, "options", f"第 {q_no} 题选项 {o['key']} 内容为空", q_no, grp_id)
                        for err_msg in check_math_syntax(o.get("text") or ""):
                            add_issue("error", "broken_math", qid, "options", f"第 {q_no} 题选项 {o['key']} 公式异常：{err_msg}", q_no, grp_id)
                    if answers:
                        valid_keys = set(keys)
                        for ans in answers:
                            if ans.strip() not in valid_keys:
                                add_issue("error", "invalid_answer_key", qid, "answers", f"第 {q_no} 题答案“{ans}”不在选项 {sorted(valid_keys)} 中", q_no, grp_id)
                elif q.get("qtype") == "choice" and sec_type != "true_false":
                    add_issue("error", "missing_options", qid, "options", f"第 {q_no} 题为选择题但缺少选项", q_no, grp_id)

                # Math checks on stem, answers, explanation, subparts
                for err_msg in check_math_syntax(stem):
                    add_issue("error", "broken_math", qid, "stem", f"第 {q_no} 题题干公式异常：{err_msg}", q_no, grp_id)
                for ans in answers:
                    for err_msg in check_math_syntax(ans):
                        add_issue("error", "broken_math", qid, "answers", f"第 {q_no} 题答案公式异常：{err_msg}", q_no, grp_id)
                for err_msg in check_math_syntax(q.get("explanation") or ""):
                    add_issue("warning", "broken_math", qid, "explanation", f"第 {q_no} 题解析公式异常：{err_msg}", q_no, grp_id)
                for p in subparts:
                    for err_msg in check_math_syntax(p.get("stem") or ""):
                        add_issue("error", "broken_math", p["id"], "stem", f"第 {q_no} 题分问公式异常：{err_msg}", q_no, grp_id)
                    for m_idx, media in enumerate(p.get("media", [])):
                        if media.get("type") == "image" and has_asset is not None and not has_asset(media.get("asset_id", "")):
                            add_issue("error", "missing_image", p["id"], f"media[{m_idx}]", f"第 {q_no} 题分问缺图", q_no, grp_id)

                # Question media checks
                for m_idx, media in enumerate(q.get("media", [])):
                    if media.get("type") == "image":
                        aid = media.get("asset_id", "")
                        if has_asset is not None and not has_asset(aid):
                            add_issue("error", "missing_image", qid, f"media[{m_idx}]", f"第 {q_no} 题缺图（资产 {aid[:12]} 不存在）", q_no, grp_id)
                    elif media.get("type") == "table":
                        rows = media.get("rows") or []
                        if not rows or any(len(r) != len(rows[0]) for r in rows):
                            add_issue("error", "invalid_table", qid, f"media[{m_idx}]", f"第 {q_no} 题表格行列不齐", q_no, grp_id)

                # Points check
                pts, pts_warn = effective_question_score(q, sec)
                if pts is not None:
                    total_score += pts
                if pts_warn:
                    add_issue("warning", "score_check", qid, "points_value", f"第 {q_no} 题：{pts_warn}", q_no, grp_id)

                # Subjective / material question scoring-point consistency check (non-blocking warning)
                if pts is not None and _is_scoring_check_eligible(q, sec_type):
                    rubric_warn = _check_scoring_text_consistency(
                        expected=pts,
                        stem=stem,
                        answers=answers,
                        explanation=q.get("explanation") or "",
                        rubric=q.get("rubric") or [],
                    )
                    if rubric_warn:
                        add_issue("warning", "rubric_score_mismatch", qid, "rubric", f"第 {q_no} 题：{rubric_warn}", q_no, grp_id)
                    for p in subparts:
                        p_pts = p.get("points_value")
                        if p_pts is not None:
                            p_warn = _check_scoring_text_consistency(
                                expected=Decimal(str(p_pts)),
                                stem=p.get("stem") or "",
                                answers=p.get("answers") or [],
                                explanation=p.get("explanation") or "",
                                rubric=p.get("rubric") or [],
                            )
                            if p_warn:
                                add_issue("warning", "rubric_score_mismatch", p["id"], "rubric", f"第 {q_no} 题分问：{p_warn}", q_no, grp_id)

    errors = [i for i in issues if i["level"] == "error"]
    warnings = [i for i in issues if i["level"] == "warning"]
    return {
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
        "question_count": q_no,
        "total_score": _num(total_score),
    }


def plan_export(
    doc: dict[str, Any],
    *,
    has_asset: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Build export preflight summary: skipped questions/groups, renumbering, new total, and filtered doc."""
    report = check_paper(doc, has_asset=has_asset)
    errors = report["errors"]

    bad_group_ids: set[str] = set()
    bad_question_ids: set[str] = set()
    reasons_by_entity: dict[str, list[str]] = {}

    for err in errors:
        eid = err["entity_id"]
        reasons_by_entity.setdefault(eid, []).append(err["message"])
        gid = err.get("group_id")
        if err.get("question_no") is None and gid:
            bad_group_ids.add(gid)
        elif err.get("question_no") is not None:
            bad_question_ids.add(eid)

    # Also mark parent question if a subpart had an error, and mark whole group if shared-blank cloze/grammar/word_bank has broken question
    q_to_group: dict[str, str] = {}
    group_types: dict[str, tuple[str, bool]] = {}
    for sec in doc.get("sections", []):
        stype = sec.get("section_type", "general")
        for grp in sec.get("groups", []):
            gid = grp["id"]
            group_types[gid] = (stype, bool(grp.get("passage_body")))
            for q in grp.get("questions", []):
                qid = q["id"]
                q_to_group[qid] = gid
                for p in q.get("subparts", []):
                    if p["id"] in bad_question_ids:
                        bad_question_ids.add(qid)
                        reasons_by_entity.setdefault(qid, []).extend(reasons_by_entity.get(p["id"], []))

    for qid in list(bad_question_ids):
        gid = q_to_group.get(qid)
        if gid:
            stype, has_passage = group_types[gid]
            if has_passage and stype in ("cloze", "grammar", "word_bank", "translation"):
                bad_group_ids.add(gid)

    skipped: list[dict[str, Any]] = []
    number_map: dict[str, int] = {}
    filtered = deepcopy(doc)
    filtered["sections"] = []

    orig_no = 0
    new_no = 0
    new_total = Decimal("0")

    for sec in doc.get("sections", []):
        new_sec = deepcopy(sec)
        new_sec["groups"] = []
        for grp in sec.get("groups", []):
            gid = grp["id"]
            grp_questions = grp.get("questions", [])
            if gid in bad_group_ids:
                grp_reasons = list(reasons_by_entity.get(gid, []))
                orig_nos = []
                for q in grp_questions:
                    orig_no += 1
                    orig_nos.append(orig_no)
                    grp_reasons.extend(reasons_by_entity.get(q["id"], []))
                skipped.append(
                    {
                        "scope": "group",
                        "entity_id": gid,
                        "original_numbers": orig_nos,
                        "reasons": list(dict.fromkeys(grp_reasons)) or ["共享材料题组存在硬错，整组跳过"],
                    }
                )
                continue

            new_grp = deepcopy(grp)
            new_grp["questions"] = []
            for q in grp_questions:
                orig_no += 1
                qid = q["id"]
                if qid in bad_question_ids:
                    skipped.append(
                        {
                            "scope": "question",
                            "entity_id": qid,
                            "original_numbers": [orig_no],
                            "reasons": list(dict.fromkeys(reasons_by_entity.get(qid, []))) or ["题目存在硬错"],
                        }
                    )
                    continue
                new_no += 1
                number_map[str(orig_no)] = new_no
                pts, _ = effective_question_score(q, sec)
                if pts is not None:
                    new_total += pts
                new_grp["questions"].append(deepcopy(q))

            if new_grp["questions"]:
                new_sec["groups"].append(new_grp)
        if new_sec["groups"]:
            filtered["sections"].append(new_sec)

    return {
        "can_export": new_no > 0,
        "original_question_count": orig_no,
        "printable_question_count": new_no,
        "skipped": skipped,
        "number_map": number_map,
        "original_total_score": report["total_score"],
        "new_total_score": _num(new_total),
        "unparsed_count": len(doc.get("unparsed_blocks") or []),
        "errors": report["errors"],
        "warnings": report["warnings"],
        "filtered_doc": filtered,
    }
