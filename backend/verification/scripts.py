"""Scripts for stem verifier."""
from __future__ import annotations

import json
import re
from backend.quality.subjects import _PROOF_RE, _SUBJECTIVE_QTYPES
from backend.verification.equivalence import (
    _FALSIFICATION_RE,
    _POLARITY_CONFLICT_GROUPS,
    _SCRIPT_STATUS_LEAD_RE,
    _SUBPART_ANS_SPLIT_RE,
    _clean_latex_text,
    _is_proof_placeholder_answer,
    _pair_answer_subparts,
    _parse_numeric_rational,
    _single_part_match,
    _split_numbered_subpart_answers,
    _strip_subpart_lead_markers,
)
from typing import Any


_QUALITATIVE_SCRIPT_STATUSES = frozenset({"QUALITATIVE", "NEEDS_HUMAN"})
_ALGEBRAIC_INEQ_RE = re.compile(r"(?:[<>]=?|[A-Za-z]\s*=\s*[^,，;；]*[A-Za-z])")
_NUM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])("
    r"[+-]?\d+(?:\.\d+)?[eE][+-]?\d+"
    r"|[+-]?\d+(?:\.\d+)?\s*\*\s*10\^\(?[+-]?\d+\)?"
    r"|\([+-]?\d+\)/\([+-]?\d+\)"
    r"|[+-]?\d+/\d+"
    r"|[+-]?\d+(?:\.\d+)?%"
    r"|[+-]?\d+(?:\.\d+)?"
    r")(?![0-9._])"
)


def _extract_numeric_tokens(text: str) -> list[tuple[Any, bool]]:
    """Extract exact (sympy.Rational, is_percent) values from prose/summary while ignoring subpart labels, var subscripts & unit powers."""
    s = _clean_latex_text(text)
    # Remove leading subpart labels like "(1) " / "(2) "
    s = _SUBPART_ANS_SPLIT_RE.sub(" ", s)
    # Remove symbolic inverse proportionality like "∝ 1/R"
    s = re.sub(r"∝\s*1/[A-Za-z][A-Za-z0-9_]*", " ", s)
    # Remove unit exponents like m^3, cm^2, s^2
    s = re.sub(r"(?<=[A-Za-z])\^\(?-?\d+\)?", "", s)
    # Remove identifier-attached subscripts like A1, U0, R2, H2O (not scientific notation like 2e7)
    s = re.sub(r"\b([A-Za-z]{1,4})_?(\d+)\b", lambda m: m.group(0) if re.fullmatch(r"\d+[eE]\d+", m.group(0)) else m.group(1), s)

    tokens: list[tuple[Any, bool]] = []
    for m in _NUM_TOKEN_RE.finditer(s):
        raw = m.group(1).strip()
        is_pct = raw.endswith("%")
        val_str = raw[:-1] if is_pct else raw
        r = _parse_numeric_rational(val_str)
        if r is not None:
            tokens.append((r, is_pct))
    return tokens


def _has_polarity_conflict(ev: str, sv: str) -> bool:
    for pat_a, pat_b in _POLARITY_CONFLICT_GROUPS:
        if (pat_a.search(sv) and pat_b.search(ev) and not pat_a.search(ev)) or (
            pat_a.search(ev) and pat_b.search(sv) and not pat_a.search(sv)
        ):
            return True
    return False


def _is_pure_math_or_formula_clause(text: str) -> bool:
    """Return True if text is a pure numeric/algebraic/coordinate answer without prose words."""
    s = _clean_latex_text(text)
    if not s:
        return False
    if re.search(r"[\u4e00-\u9fff]", s):
        return False
    # If it contains >=2-letter English prose words (other than known units/short var labels), treat as summary prose
    words = re.findall(r"[A-Za-z]{2,}", s)
    known = {"cm", "mm", "km", "kg", "mg", "ml", "pa", "kpa", "min", "mmhg", "area", "ad", "be", "cf", "ab", "ac", "bc", "ef", "op", "sin", "cos", "tan", "sqrt", "abs"}
    prose_words = [w for w in words if w.lower() not in known]
    return len(prose_words) == 0


def _reconcile_verified_script_summary(
    expected_answers: list[str],
    s_ans: str,
    blind_answer: str,
    *,
    is_choice: bool,
) -> tuple[str | None, str]:
    """Deterministic anti-cheat check for VERIFIED (assertions_passed=True) script summaries containing
    English/proof/prose descriptions.
    Returns (status, note):
      - (None, reason) when any numeric/algebraic/polarity/falsification conflict exists -> caller MUST force MISMATCH (P0).
      - ("MATCH", note) when all quantitative items agree 100% and non-exact clauses are matched by blind_answer or exact numeric multisets.
      - ("NEEDS_HUMAN", note) when zero numeric/polarity conflict exists but proof/qualitative prose needs human spot-check (P1).
    """
    if is_choice or not expected_answers or not s_ans:
        return None, ""
    exp_joined = " | ".join(expected_answers)

    # 1. Hard guard against any falsification/refutation marker in computed_answer
    if _FALSIFICATION_RE.search(s_ans) and not _FALSIFICATION_RE.search(exp_joined):
        return None, "脚本输出含否定/反例结论"

    # 2. Multi-blank pipe-separated fill questions must match blank-for-blank; never soften numeric mismatch.
    # Numbered multi-subpart subjective solutions (e.g. ["(1) 3000 N", "(2) ..."]) proceed to subpart pairing below.
    if (len(expected_answers) > 1 or any("|" in a for a in expected_answers)) and not _split_numbered_subpart_answers(exp_joined):
        return None, "多空客观题存在空位不一致"

    # 3. Pair up subparts (1)...(2)... if present; otherwise compare whole/semicolon clauses
    pairs, pair_err = _pair_answer_subparts(exp_joined, s_ans)
    if pairs is None:
        return None, pair_err
    blind_subs = dict(_split_numbered_subpart_answers(blind_answer)) if blind_answer else {}

    needs_human_clauses = 0
    matched_summary_clauses = 0

    for sub_no, ev, sv in pairs:
        if _single_part_match(ev, sv):
            continue

        # Reject falsification or polarity contradiction on this subpart
        if _FALSIFICATION_RE.search(sv) and not _FALSIFICATION_RE.search(ev):
            return None, f"第({sub_no})问存在否定结论冲突" if sub_no else "存在否定结论冲突"
        if _has_polarity_conflict(ev, sv):
            return None, f"第({sub_no})问存在方向/结论极性矛盾" if sub_no else "存在方向/结论极性矛盾"

        # Proof placeholder (e.g. "见解析") with verified script (assertions_passed=True, no falsification)
        # routes to P1 NEEDS_HUMAN rather than silent MATCH or false numeric mismatch.
        if _is_proof_placeholder_answer(ev):
            needs_human_clauses += 1
            continue

        # If both sides are pure numeric/algebraic formulas (no prose summary), failure of _single_part_match is a HARD contradiction!
        ev_lead, sv_lead = _strip_subpart_lead_markers(ev, sv)
        if _is_pure_math_or_formula_clause(ev_lead) and _is_pure_math_or_formula_clause(sv_lead):
            return None, "数值或代数表达式实算不一致"
        # Algebraic equation/inequality on a single-item non-prose clause must match algebraically
        is_proof_prose = bool(
            re.search(r"(?:由\s*[（(]?\d+[）)]?\s*得|因为|所以|故|因此|综上|求证|证明|全等|相似)", ev_lead)
            or (_SCRIPT_STATUS_LEAD_RE.match(s_ans) and not _extract_numeric_tokens(sv_lead))
        )
        if (
            _ALGEBRAIC_INEQ_RE.search(ev_lead)
            and _ALGEBRAIC_INEQ_RE.search(sv_lead)
            and len(re.findall(r"[\u4e00-\u9fff]", ev_lead)) < 3
            and not is_proof_prose
        ):
            return None, "方程或不等式实算不一致"

        # If both sides carry inequality operators, verify inequality directions match (prevents x>=20 vs x<=20 bypass)
        ev_ineqs = re.findall(r"<=|>=|<|>", ev_lead)
        sv_ineqs = re.findall(r"<=|>=|<|>", sv_lead)
        if ev_ineqs and sv_ineqs and sorted(ev_ineqs) != sorted(sv_ineqs):
            return None, f"第({sub_no})问不等号方向不一致" if sub_no else "不等号方向不一致"

        # Strict numeric-value consistency: EVERY numeric value in script computed_answer MUST appear in expected!
        sv_nums = _extract_numeric_tokens(sv_lead)
        ev_nums = _extract_numeric_tokens(ev_lead)
        if sv_nums:
            if not ev_nums:
                return None, "脚本含实算数值但参考答案无对应数值"
            ev_set = set(ev_nums)
            for num_tok in sv_nums:
                if num_tok not in ev_set:
                    return None, f"脚本数值 {num_tok[0]} 与参考答案不一致"
            # Also check reverse when sv is a quantitative summary with all answers listed (avoid missing key wrong number in ev)
            sv_set = set(sv_nums)
            if sv_set == ev_set:
                # Check if prose is purely quantitative summary (no proof/qualitative law)
                if not re.search(r"(?:proved|proof|increases|decreases|control|constant|∝|证明|见解析|反比|正比)", sv, re.I):
                    matched_summary_clauses += 1
                    continue

        # Check if blind_answer verbatim matches this subpart (only reached AFTER passing all numeric/polarity checks above!)
        b_sub = blind_subs.get(sub_no) if sub_no is not None else blind_answer
        if b_sub and _single_part_match(ev, b_sub) and not re.search(r"(?:proved|proof|证明|见解析)", ev + " " + sv, re.I):
            matched_summary_clauses += 1
            continue

        needs_human_clauses += 1

    if needs_human_clauses == 0 and matched_summary_clauses > 0:
        return "MATCH", "脚本校验通过且全部关键数值与参考答案一致（已忽略英文/单位摘要格式差异）"
    if needs_human_clauses > 0:
        return "NEEDS_HUMAN", "脚本校验已通过且数值无冲突，含证明或定性表述差异建议人工抽检"
    return "MATCH", "脚本校验通过且答案一致"


def _is_human_only_question(item: dict[str, Any]) -> bool:
    q = item["question"]
    stem = str(q.get("stem") or "")
    qtype = str(q.get("qtype") or "").strip().lower()
    sec_type = item["section_type"]
    if qtype in ("writing", "essay", "proof") or sec_type == "writing":
        return True
    if _PROOF_RE.search(stem):
        return True
    exp_text = " ".join(str(a or "") for a in (q.get("answers") or []))
    if (qtype in _SUBJECTIVE_QTYPES or sec_type in _SUBJECTIVE_QTYPES) and len(exp_text) >= 45:
        return True
    return False


_SCRIPT_UNSOLVABLE_STATUSES = frozenset(
    {"UNSOLVABLE", "FALSE_PROPOSITION", "CONTRADICTION", "INVALID_PROBLEM"}
)
_SCRIPT_FAIL_STATUSES = frozenset({"MISMATCH", "FAILED", "ERROR"})
_SCRIPT_SIGNAL_KEYS = (
    "computed_answer",
    "assertions_passed",
    "counterexample_found",
    "script_status",
    "evidence",
    "checks",
)


def parse_script_output(raw: Any) -> Any:
    """Parse structured JSON from a script stdout string, dict, or list."""
    if raw is None or isinstance(raw, (dict, list)):
        return raw
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    # Strip optional markdown code fences
    fence_match = re.search(r"```(?:json)?\s*([\[{].*?[\]}])\s*```", s, re.DOTALL | re.IGNORECASE)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except Exception:
            pass
    try:
        return json.loads(s)
    except Exception:
        pass
    # Fallback: locate the last valid JSON object/array printed on stdout
    for start_ch, end_ch in (("[", "]"), ("{", "}")):
        r_end = s.rfind(end_ch)
        if r_end == -1:
            continue
        pos = s.find(start_ch)
        while pos != -1 and pos < r_end:
            try:
                return json.loads(s[pos : r_end + 1])
            except Exception:
                pos = s.find(start_ch, pos + 1)
    # NDJSON fallback: parse line-by-line JSON objects
    nd_items: list[dict[str, Any]] = []
    for ln in s.splitlines():
        ln = ln.strip()
        if ln.startswith("{") and ln.endswith("}"):
            try:
                obj = json.loads(ln)
                if isinstance(obj, dict):
                    nd_items.append(obj)
            except Exception:
                continue
    return nd_items if nd_items else None


def _coerce_computed_answer(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return " | ".join(str(v).strip() for v in val if str(v or "").strip())
    if isinstance(val, dict):
        return json.dumps(val, ensure_ascii=False)
    return str(val).strip()


def _normalize_script_record(raw: Any, *, allow_generic_answer: bool = False) -> dict[str, Any] | None:
    parsed = parse_script_output(raw)
    if isinstance(parsed, list):
        # Single-item list attached to one question entry
        if len(parsed) == 1 and isinstance(parsed[0], dict):
            parsed = parsed[0]
        else:
            return None
    if not isinstance(parsed, dict):
        return None
    has_signal = any(k in parsed for k in _SCRIPT_SIGNAL_KEYS) or (
        allow_generic_answer and ("answer" in parsed or "status" in parsed)
    )
    if not has_signal:
        return None
    computed_raw = parsed.get("computed_answer")
    if computed_raw is None and allow_generic_answer:
        computed_raw = parsed.get("answer")
    computed_answer = _coerce_computed_answer(computed_raw)
    assertions_passed = parsed.get("assertions_passed")
    if not isinstance(assertions_passed, bool):
        assertions_passed = None
    counterexample_raw = parsed.get("counterexample_found")
    counterexample_found = bool(counterexample_raw)
    counterexample_detail = (
        counterexample_raw
        if isinstance(counterexample_raw, (str, dict, list)) and counterexample_raw
        else None
    )
    script_status = str(
        parsed.get("script_status") or (parsed.get("status") if allow_generic_answer else "") or ""
    ).strip().upper()
    evidence_parts: list[str] = []
    for k in ("evidence", "details", "checks"):
        ev = parsed.get(k)
        if isinstance(ev, str) and ev.strip():
            evidence_parts.append(ev.strip())
        elif isinstance(ev, (dict, list)) and ev:
            evidence_parts.append(json.dumps(ev, ensure_ascii=False))
    if counterexample_detail is not None:
        detail_str = (
            counterexample_detail
            if isinstance(counterexample_detail, str)
            else json.dumps(counterexample_detail, ensure_ascii=False)
        )
        if detail_str not in " ".join(evidence_parts):
            evidence_parts.append(f"反例={detail_str}")
    return {
        "computed_answer": computed_answer,
        "assertions_passed": assertions_passed,
        "counterexample_found": counterexample_found,
        "script_status": script_status,
        "unsolvable": bool(parsed.get("unsolvable")),
        "evidence": "；".join(evidence_parts),
    }
