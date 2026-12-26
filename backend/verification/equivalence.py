"""Equivalence for stem verifier."""
from __future__ import annotations

import re
from backend.math_verify import expression, normalize_math
from decimal import Decimal


_LATEX_TEXT_CMD_RE = re.compile(r"\\(?:text|mathrm|operatorname|mathbf)\{([^{}]*)\}")
_LATEX_SIZE_CMD_RE = re.compile(r"\\(?:left|right|(?:[Bb]igg?)[lr]?)(?![A-Za-z])")
_SCRIPT_STATUS_LEAD_RE = re.compile(
    r"^(?:PROVED|VERIFIED|PROOF|命题(?:恒)?成立|证明(?:恒)?成立)\s*[:：]\s*",
    re.IGNORECASE,
)
_SUBPART_ANS_SPLIT_RE = re.compile(r"(?:^|[;；。|｜\n])\s*[（(]\s*(\d{1,2})\s*[）)]\s*")
_CN_ANSWER_LEAD_RE = re.compile(
    r"^(?:"
    r"(?:原|该)?不等式(?:组)?的?解集"
    r"|解集"
    r"|(?:直线|函数|一次函数|正比例函数|反比例函数|二次函数|抛物线)(?:\s*[A-Za-z0-9_]{1,6})?\s*的?(?:函数)?解析式"
    r"|(?:函数)?(?:解析式|关系式|表达式)"
    r"|(?:与\s*[xyXY]\s*轴的?)?交点(?:坐标)?"
    r"|(?:所有)?(?:满足条件的?|符合条件的?|所求的?)?(?:点|顶点|交点|动点)(?:\s*[A-Za-z](?:_?\d)?)?\s*的?坐标"
    r"|(?:所有)?(?:满足条件的?|符合条件的?|所求的?)?坐标"
    r"|(?:[△∠⊙]?\s*[A-Za-z0-9_']{1,6}\s*的)(?:面积|周长|长度|长|高|底|半径|直径|度数|体积)"
    r"|(?:最大|最小)(?:值|面积|周长|长度)?"
    r")\s*(?:为|是|等于|[:：])\s*"
)
_EXPLANATORY_PAREN_REMARK_RE = re.compile(
    r"\s*[（(]\s*(?:其中|注\s*[:：]|此时|与点)[^()（）]*(?:\([^()]*\)[^()（）]*)*[)）]\s*$"
)
_EXPLANATORY_REJECT_RE = re.compile(
    r"(?:舍去|不合题意|不成立|矛盾|无解|反例|除外|不能|不满足|错误|false|fail)",
    re.IGNORECASE,
)
_ONE_SIDED_DOMAIN_NOTE_RE = re.compile(
    r"(?<=[\dA-Za-z])(?:\s*[（(]\s*[^()（）]*[<>]=?[^()（）]*[)）])"
)
_PROOF_PLACEHOLDER_RE = re.compile(
    r"^(?:见解析|略|证明略|证明见解析|详见解析|见解答|解答见解析|过程略|过程见解析)"
    r"(?:\s*[（(][^）)]*[）)])?\s*[。.]?$"
)
_COORD_PAIR_RE = re.compile(r"^(?:[A-Za-z](?:_?\d)?\s*)?\(\s*([^,，()]+)\s*[,，]\s*([^,，()]+)\s*\)$")
_SCI_NOTATION_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)[eE]([+-]?\d+)(?![A-Za-z0-9_])")
_UNICODE_SUB_TRANS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_UNICODE_SUP_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_UNICODE_SUP_RUN_RE = re.compile(r"[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+")
_TRAILING_UNIT_RE = re.compile(
    r"^(.*?)(?:"
    r"kg/m\^3|g/cm\^3|m/s\^2|m/s|km/h|N/kg|J/kg"
    r"|°C|℃|°"
    r"|cm\^3|cm\^2|mm\^2|m\^3|m\^2"
    r"|kPa|Pa|kΩ|Ω|mL|mA|mV|kV|kW|kg|mg|km|cm|mm|min|mmHg|yuan"
    r"|N|V|A|W|J|L|g|m|s|h|%"
    r"|元|本|个|度|小时|分钟|秒|米|厘米|克|千克|牛|帕|伏|安|欧"
    r")$"
)
_UNIT_SCALES_TO_BASE: dict[str, tuple[str, Decimal]] = {
    "m": ("length", Decimal("1")),
    "cm": ("length", Decimal("0.01")),
    "mm": ("length", Decimal("0.001")),
    "km": ("length", Decimal("1000")),
    "m^3": ("volume", Decimal("1")),
    "cm^3": ("volume", Decimal("0.000001")),
    "l": ("volume", Decimal("0.001")),
    "ml": ("volume", Decimal("0.000001")),
    "kg": ("mass", Decimal("1")),
    "g": ("mass", Decimal("0.001")),
    "mg": ("mass", Decimal("0.000001")),
    "kpa": ("pressure", Decimal("1000")),
    "pa": ("pressure", Decimal("1")),
    "kω": ("resistance", Decimal("1000")),
    "ω": ("resistance", Decimal("1")),
    "ma": ("current", Decimal("0.001")),
    "a": ("current", Decimal("1")),
    "mv": ("voltage", Decimal("0.001")),
    "kv": ("voltage", Decimal("1000")),
    "v": ("voltage", Decimal("1")),
    "kw": ("power", Decimal("1000")),
    "w": ("power", Decimal("1")),
    "kg/m^3": ("density", Decimal("1")),
    "g/cm^3": ("density", Decimal("1000")),
}
_VAR_PREFIX_RE = re.compile(
    r"^(?:"
    r"∠[A-Za-z0-9_]+"
    r"|(?:Area|Perimeter|Volume|T_stop|max\s+profit|min\s+cost|R_?[A-Za-z0-9]+|U_?\d+|I_?\d*|F_?[A-Za-z0-9]*|V_?[A-Za-z0-9]*|[A-Za-z]{1,4}(?:_?[0-9A-Za-z])?)"
    r")\s*=\s*",
    re.IGNORECASE,
)
_CN_QUANTITY_PREFIX_RE = re.compile(
    r"^(?:此时|最大|最小|最多|最少|总共|一共|共有|共|约|约为|大约|需要|还需|需|购进|装载|所受|受到|浸入|排开|自动停止加热时|电压表示数为?|电流表示数为?|水温为?|深度为?|压强为?|浮力为?|质量为?|体积为?|电阻为?|电流为?|电压为?|长度为?|面积为?|周长为?|高度为?|时间为?|温度为?|最多装载|最大浮力|所有整数解为|整数解为|解为|答案为)[\s:：为是]*"
)
_CN_QUANTITY_SUFFIX_RE = re.compile(r"[\s]*(?:物资|元|本|个|溶液|水|左右)$")
_POLARITY_CONFLICT_GROUPS: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (re.compile(r"(?:不能|不可以|无法|不成立|不存在|无解|错误|false|fail)", re.I), re.compile(r"(?:(?<!不)能够|(?<!不)能(?!量)|(?<!不)可以|(?<!不)成立|(?<!不)存在)", re.I)),
    (re.compile(r"(?:变大|增大|升高|上升|增加|偏大|大于)"), re.compile(r"(?:变小|减小|降低|下降|减少|偏小|小于|不变)")),
    (re.compile(r"(?:变小|减小|降低|下降|减少|偏小|小于)"), re.compile(r"(?:变大|增大|升高|上升|增加|偏大|大于|不变)")),
    (re.compile(r"不变"), re.compile(r"(?:变大|增大|变小|减小|升高|降低|上升|下降)")),
)
_FALSIFICATION_RE = re.compile(r"(?:\bFALSE\b|\bFAIL(?:ED)?\b|不成立|命题错误|反例|≇|≠|!=|无解|不存在|舍去|不合题意|不符合题意)", re.I)


def _replace_unicode_sup(m: re.Match[str]) -> str:
    exp = m.group(0).translate(_UNICODE_SUP_TRANS)
    return f"^({exp})" if exp.startswith(("-", "+")) else f"^{exp}"


def _clean_latex_text(val: str) -> str:
    s = str(val or "").strip()
    s = s.replace("$", "")
    while True:
        updated = _LATEX_TEXT_CMD_RE.sub(r"\1", s)
        if updated == s:
            break
        s = updated
    s = _LATEX_SIZE_CMD_RE.sub("", s)
    s = s.translate(_UNICODE_SUB_TRANS)
    s = _UNICODE_SUP_RUN_RE.sub(_replace_unicode_sup, s)
    s = re.sub(r"\^(?:\{\\circ\}|\\circ)\s*C\b", "°C", s)
    s = re.sub(r"\^(?:\{\\circ\}|\\circ)", "°", s)
    s = s.replace("℃", "°C")
    s = s.replace(r"\%", "%")
    s = s.replace(r"\,", " ").replace(r"\;", " ").replace(r"\!", "").replace(r"\quad", " ").replace(r"\qquad", " ")
    s = s.replace(r"\le", "<=").replace(r"\leq", "<=").replace("≤", "<=")
    s = s.replace(r"\ge", ">=").replace(r"\geq", ">=").replace("≥", ">=")
    s = s.replace(r"\times", "*").replace(r"\cdot", "*").replace("×", "*")
    s = s.replace(r"\Omega", "Ω").replace(r"\angle", "∠")
    s = re.sub(r"\\(?:triangle|bigtriangleup)(?![A-Za-z])", "△", s)
    s = re.sub(r"\\cong(?![A-Za-z])", "≌", s)
    s = re.sub(r"\\parallel(?![A-Za-z])", "∥", s)
    s = re.sub(r"\\perp(?![A-Za-z])", "⊥", s)
    while True:
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\{([^{}]+)\}\s*([0-9A-Za-z])", r"(\1)/(\2)", updated)
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\s*([0-9A-Za-z])\{([^{}]+)\}", r"(\1)/(\2)", updated)
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\s*([0-9A-Za-z])\s*([0-9A-Za-z])", r"(\1)/(\2)", updated)
        if updated == s:
            break
        s = updated
    # Normalize LaTeX brace exponents such as 10^{-4} -> 10^(-4), m^{3} -> m^3
    s = re.sub(r"\^\{(-?\d+)\}", lambda m: f"^({m.group(1)})" if m.group(1).startswith("-") else f"^{m.group(1)}", s)
    # Normalize letter_digit subscripts such as A_1 / A_{1} -> A1, U_0 -> U0
    s = re.sub(r"\b([A-Za-z])_\{?(\d+)\}?\b", r"\1\2", s)
    return s.strip()


def _norm_unit(u: str) -> str:
    s = str(u or "").strip()
    s = s.replace("℃", "°C").replace("°c", "°C")
    if s in ("元", "yuan", "YUAN"):
        return "元"
    if s in ("Ω", "ω", "欧"):
        return "ω"
    if s in ("°C", "°c"):
        return "°c"
    if s in ("°", "度"):
        return "°"
    return s.lower()


def _strip_var_prefix(val: str) -> str:
    s = _clean_latex_text(val)
    s = _VAR_PREFIX_RE.sub("", s).strip()
    s = normalize_math(s)
    # Strip trailing domain constraint like (0<=x<=40) when comparing formulas like y=-2x+240
    s = re.sub(r"\([^()]*[<>]=?[^()]*\)$", "", s).strip()
    # Expand scientific notation e.g. 2e7 -> 2*10**7, 8e-4 -> 8*10**(-4)
    s = _SCI_NOTATION_RE.sub(r"(\1*10**(\2))", s)
    # Strip any remaining short variable assignment such as x=, y=, AD=, CF=, BE=, x1=
    s = _VAR_PREFIX_RE.sub("", s).strip()
    return s.strip()


def _extract_unit_and_value(val: str) -> tuple[str, str]:
    s = _clean_latex_text(val)
    s = _VAR_PREFIX_RE.sub("", s).strip()
    s = re.sub(r"\s+", "", s)
    m = _TRAILING_UNIT_RE.match(s)
    if m and m.group(1) and re.search(r"\d", m.group(1)):
        unit = s[len(m.group(1)):]
        return m.group(1), unit
    return s, ""


def _parse_numeric_rational(val: str):
    """Parse a pure numeric/scientific/fraction expression into a sympy Rational, or None."""
    import sympy as sp

    s = _strip_var_prefix(val)
    if not s or re.search(r"[A-Za-z]", s):
        return None
    try:
        x = sp.Symbol("x", real=True)
        e, _ = expression(s, x)
        v = sp.simplify(e.doit())
        if v.is_number and v.is_real:
            return sp.nsimplify(v, rational=True)
    except Exception:
        pass
    # Fallback for large exponents like 10**9 or 10**(-9)
    try:
        m_sci = re.fullmatch(r"\(?([+-]?\d+(?:\.\d+)?)\*10\*\*\(([+-]?\d+)\)\)?", s)
        if m_sci:
            mant = sp.Rational(m_sci.group(1))
            exp = int(m_sci.group(2))
            if abs(exp) <= 30:
                return mant * (sp.Integer(10) ** exp)
    except Exception:
        pass
    return None


def _unit_scaled_equivalent(va: str, ua: str, vb: str, ub: str) -> bool:
    na = _norm_unit(ua)
    nb = _norm_unit(ub)
    if na not in _UNIT_SCALES_TO_BASE or nb not in _UNIT_SCALES_TO_BASE:
        return False
    dim_a, scale_a = _UNIT_SCALES_TO_BASE[na]
    dim_b, scale_b = _UNIT_SCALES_TO_BASE[nb]
    if dim_a != dim_b:
        return False
    ra = _parse_numeric_rational(va)
    rb = _parse_numeric_rational(vb)
    if ra is None or rb is None:
        return False
    import sympy as sp

    return sp.simplify(ra * sp.Rational(str(scale_a)) - rb * sp.Rational(str(scale_b))) == 0


def _strip_equivalent_paren_note(val: str) -> str:
    """Strip trailing parenthetical equivalent note like '24/5 (4.8)', '4.8（或 24/5）', or '0.08 m (8 cm)'.
    Only strips when the parenthetical value is mathematically/unit-equivalent to the main value.
    """
    s = _clean_latex_text(val)
    m = re.match(r"^(.*?)\s*[（(]\s*(?:或\s*)?([^()（）]+?)\s*[)）]\s*$", s)
    if not m:
        return s
    main_part = m.group(1).strip()
    alt_part = m.group(2).strip()
    if not main_part or not alt_part:
        return s
    # Avoid stripping coordinate pairs like "(2, 4)" or "A(8, 0)"
    if re.search(r"[,，]", alt_part):
        return s
    if _math_values_equivalent(main_part, alt_part, _allow_paren_strip=False):
        return main_part
    return s


def _strip_cn_quantity_wrappers(val: str) -> str:
    """Strip short Chinese label wrappers around a single numeric/unit quantity (e.g. '最大浮力 4000 N' -> '4000 N')."""
    s = _clean_latex_text(val)
    if not s or not re.search(r"[\u4e00-\u9fff]", s):
        return s
    if _FALSIFICATION_RE.search(s) or re.search(r"(?:大于|小于|偏大|偏小|变大|变小|不变|不能)", s):
        return s
    prev = None
    cur = s
    while cur != prev:
        prev = cur
        cur = _CN_QUANTITY_PREFIX_RE.sub("", cur).strip()
        cur = _CN_QUANTITY_SUFFIX_RE.sub("", cur).strip()
    # Also strip short leading Chinese noun phrase before a numeric value (e.g. "深度 0.08 m", "电压表示数 8 V")
    m_short = re.match(r"^[\u4e00-\u9fff]{1,8}[\s:：为是]*([+-]?\d.*)$", cur)
    if m_short:
        cand = m_short.group(1).strip()
        # Ensure candidate itself has no remaining Chinese words (other than trailing unit)
        cand_val, _ = _extract_unit_and_value(_strip_equivalent_paren_note(cand))
        if not re.search(r"[\u4e00-\u9fff]", cand_val):
            cur = cand
    return cur


def _math_values_equivalent(a: str, b: str, *, _allow_paren_strip: bool = True) -> bool:
    import sympy as sp

    if _allow_paren_strip:
        a = _strip_equivalent_paren_note(a)
        b = _strip_equivalent_paren_note(b)

    ca_text = _clean_latex_text(a)
    cb_text = _clean_latex_text(b)

    # Coordinate pair equivalence e.g. P(2, 4) vs (2, 4), A_1(2,-1) vs A1(2,-1), (7/4, 0) vs (1.75, 0)
    ca = _COORD_PAIR_RE.match(ca_text)
    cb = _COORD_PAIR_RE.match(cb_text)
    if ca and cb:
        return _math_values_equivalent(ca.group(1), cb.group(1)) and _math_values_equivalent(
            ca.group(2), cb.group(2)
        )

    # Handle physical/currency units (both two-sided matching/scaled units and single-sided unit on fill blanks)
    a_work = _strip_cn_quantity_wrappers(a)
    b_work = _strip_cn_quantity_wrappers(b)
    if _allow_paren_strip:
        a_work = _strip_equivalent_paren_note(a_work)
        b_work = _strip_equivalent_paren_note(b_work)

    va, ua = _extract_unit_and_value(a_work)
    vb, ub = _extract_unit_and_value(b_work)
    if ua and ub:
        if _norm_unit(ua) == _norm_unit(ub):
            a_work, b_work = va, vb
        elif _unit_scaled_equivalent(va, ua, vb, ub):
            return True
        else:
            return False
    elif ua and not ub and _norm_unit(ua) != "%":
        a_work = va
    elif ub and not ua and _norm_unit(ub) != "%":
        b_work = vb

    na = _strip_var_prefix(a_work)
    nb = _strip_var_prefix(b_work)
    if not na or not nb:
        return False
    if na.lower() == nb.lower():
        return True
    try:
        x = sp.Symbol("x", real=True)
        sym_map = {
            name: sp.Symbol(name, real=True)
            for name in ("y", "z", "a", "b", "c", "d", "k", "m", "n", "t", "p", "q", "r", "v", "I", "R", "U")
        }
        ea, _ = expression(na, x, symbols=sym_map)
        eb, _ = expression(nb, x, symbols=sym_map)
        diff = sp.simplify(ea.doit() - eb.doit())
        return diff == 0
    except Exception:
        ra = _parse_numeric_rational(na)
        rb = _parse_numeric_rational(nb)
        if ra is not None and rb is not None:
            return sp.simplify(ra - rb) == 0
        return False


def _normalize_plain_answer(text: str) -> str:
    s = _clean_latex_text(text).lower()
    s = re.sub(r"[\s。，,；;：:、.．!?？！'\"`“”‘’()（）\[\]]+", "", s)
    return s


def _split_outside_parens(text: str, *, include_comma: bool = True, include_or: bool = True) -> list[str]:
    """Split text on separators outside (), （）, and [] so coordinates like (2, -1) and LaTeX \\, / \\; stay intact."""
    s = _clean_latex_text(text)
    if not s:
        return []
    seps = {"、", ";", "；", "|", "｜", "\n"}
    if include_comma:
        seps.update({",", "，"})
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in "（([":
            depth += 1
            buf.append(ch)
        elif ch in "）)]":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch in seps:
            token = "".join(buf).strip()
            if token:
                parts.append(token)
            buf = []
        elif depth == 0 and include_or and ch == "或":
            token = "".join(buf).strip()
            if token:
                parts.append(token)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _strip_cn_answer_lead(val: str) -> str:
    """Strip harmless descriptive Chinese lead phrases before formulas/inequalities/coordinates.
    Never strips when negation or falsification markers are present.
    """
    s = _clean_latex_text(val)
    if not s or not re.search(r"[\u4e00-\u9fff]", s):
        return s
    if _FALSIFICATION_RE.search(s) or re.search(r"(?:不存在|无解|没有|不能)", s):
        return s
    prev = None
    cur = s
    while cur != prev:
        prev = cur
        cur = re.sub(r"^存在\s*[，,：:；;\s]*", "", cur).strip()
        cur = _CN_ANSWER_LEAD_RE.sub("", cur).strip()
    return cur


def _strip_explanatory_paren_remark(val: str) -> str:
    """Strip non-contradictory trailing Chinese explanatory notes like '（其中(6, 0)与点C重合）'.
    Never strips remarks containing rejection/contradiction markers such as '舍去'/'不合题意'.
    """
    s = _clean_latex_text(val)
    m = _EXPLANATORY_PAREN_REMARK_RE.search(s)
    if not m:
        return s
    remark = m.group(0)
    if _EXPLANATORY_REJECT_RE.search(remark):
        return s
    trimmed = s[: m.start()].strip()
    return trimmed if trimmed else s


def _strip_one_sided_domain_note(ev: str, sv: str) -> tuple[str, str]:
    """Strip a parenthetical domain annotation attached to a formula (e.g. 'w=2x+300（20≤x≤30，x为整数）')
    only when present on one side and absent on the other, so domain contradictions are never hidden.
    """
    e = _clean_latex_text(ev)
    s = _clean_latex_text(sv)
    has_e_ineq = bool(re.search(r"[<>]=?", e))
    has_s_ineq = bool(re.search(r"[<>]=?", s))
    if has_s_ineq and not has_e_ineq and "=" in s and _ONE_SIDED_DOMAIN_NOTE_RE.search(s):
        s = _ONE_SIDED_DOMAIN_NOTE_RE.sub("", s).strip()
    elif has_e_ineq and not has_s_ineq and "=" in e and _ONE_SIDED_DOMAIN_NOTE_RE.search(e):
        e = _ONE_SIDED_DOMAIN_NOTE_RE.sub("", e).strip()
    return e, s


def _strip_subpart_lead_markers(exp: str, blind: str) -> tuple[str, str]:
    """Strip harmless leading list/existence/descriptive markers when neither side negates."""
    e = re.sub(r"^[（(]\s*\d{1,2}\s*[）)](?!\s*[/\^*+\-])\s*", "", str(exp or "").strip()).strip()
    b = re.sub(r"^[（(]\s*\d{1,2}\s*[）)](?!\s*[/\^*+\-])\s*", "", str(blind or "").strip()).strip()
    e = _strip_explanatory_paren_remark(e)
    b = _strip_explanatory_paren_remark(b)
    e, b = _strip_one_sided_domain_note(e, b)
    has_neg = bool(
        re.search(r"(?:不存在|无解|没有|不能)", e)
        or re.search(r"(?:不存在|无解|没有|不能)", b)
    )
    if not has_neg:
        e = _strip_cn_answer_lead(e)
        b = _strip_cn_answer_lead(b)
    # Strip leading point/set label like "C: ..." or "M: ..." or "M 的坐标为 ..."
    e = re.sub(r"^(?:[A-Za-z](?:_?\d)?\s*(?:[:：]|的坐标为)\s*)", "", e).strip()
    b = re.sub(r"^(?:[A-Za-z](?:_?\d)?\s*(?:[:：]|的坐标为)\s*)", "", b).strip()
    # Strip leading integer-solution list wrappers like "integers: [1, 2]" vs "所有整数解为 1, 2"
    m_e_int = re.match(r"^(?:所有)?整数解(?:为|有|是)?\s*[:：]?\s*(.+)$", e)
    m_b_int = re.match(r"^(?:integers?|integer\s+solutions?)\s*[:：=]?\s*\[([^\[\]]+)\]$", b, re.I)
    if m_e_int and m_b_int:
        e = m_e_int.group(1).strip()
        b = m_b_int.group(1).strip()
    return e, b


def _split_numbered_subpart_answers(text: str) -> list[tuple[int, str]]:
    """Split '(1) ...；(2) ...' or 'PROVED: (1) ...; (2) ...' into ordered [(1, ...), (2, ...)] pairs."""
    s = _SCRIPT_STATUS_LEAD_RE.sub("", str(text or "").strip()).strip()
    matches = list(_SUBPART_ANS_SPLIT_RE.finditer(s))
    if len(matches) < 2:
        return []
    ordered: list[re.Match[str]] = []
    expected_num = 1
    for m in matches:
        num = int(m.group(1))
        if not ordered:
            if num == 1:
                ordered.append(m)
                expected_num = 2
        elif num == expected_num:
            ordered.append(m)
            expected_num += 1
    if len(ordered) < 2:
        ordered = matches
    out: list[tuple[int, str]] = []
    for idx, m in enumerate(ordered):
        num = int(m.group(1))
        start = m.end()
        end = ordered[idx + 1].start() if idx + 1 < len(ordered) else len(s)
        body = s[start:end].strip().strip("；;。.")
        out.append((num, body))
    return out


def _pair_answer_subparts(exp_text: str, other_text: str) -> tuple[list[tuple[int | None, str, str]] | None, str]:
    """Align numbered subparts (1)(2)(3) or semicolon/newline clauses between two answers."""
    exp_subs = _split_numbered_subpart_answers(exp_text)
    other_subs = _split_numbered_subpart_answers(other_text)
    if exp_subs and other_subs:
        if len(exp_subs) != len(other_subs) or [n for n, _ in exp_subs] != [n for n, _ in other_subs]:
            return None, "小问编号或数量不一致"
        return [(n, ev, sv) for (n, ev), (_, sv) in zip(exp_subs, other_subs)], ""
    exp_clauses = _split_outside_parens(exp_text, include_comma=False, include_or=False)
    other_clauses = _split_outside_parens(other_text, include_comma=False, include_or=False)
    if len(exp_clauses) > 1 and len(exp_clauses) == len(other_clauses):
        return [(idx, ev, sv) for idx, (ev, sv) in enumerate(zip(exp_clauses, other_clauses), 1)], ""
    return [(None, exp_text, other_text)], ""


def _is_proof_placeholder_answer(text: str) -> bool:
    """Return True when the reference answer is a proof/derivation placeholder (e.g. '见解析' or '见解析（...）')."""
    s = _clean_latex_text(text).strip()
    if not s:
        return False
    return bool(_PROOF_PLACEHOLDER_RE.match(s))


def _unordered_items_match(
    exp_items: list[str],
    blind_items: list[str],
    *,
    allow_plain: bool = True,
) -> bool:
    """Exact 1-to-1 unordered set comparator for coordinate/value lists."""
    if len(exp_items) <= 1 or len(exp_items) != len(blind_items):
        return False
    unmatched = list(blind_items)
    for ei in exp_items:
        found_idx = None
        for i, bi in enumerate(unmatched):
            ei_s, bi_s = _strip_subpart_lead_markers(ei, bi)
            if (
                (allow_plain and _normalize_plain_answer(ei_s) == _normalize_plain_answer(bi_s))
                or _math_values_equivalent(ei_s, bi_s)
            ):
                found_idx = i
                break
        if found_idx is None:
            return False
        unmatched.pop(found_idx)
    return True


def _single_part_match(exp: str, blind: str) -> bool:
    exp_s, blind_s = _strip_subpart_lead_markers(exp, blind)
    if _normalize_plain_answer(exp_s) == _normalize_plain_answer(blind_s):
        return True
    if _math_values_equivalent(exp_s, blind_s):
        return True
    # Multi-item within a single subpart (e.g. "A1(2,-1), B1(5,1), C1(6,-3)" or "C(18,0) 或 C(7/4,0)")
    exp_items = _split_outside_parens(exp_s, include_comma=True, include_or=True)
    blind_items = _split_outside_parens(blind_s, include_comma=True, include_or=True)
    return _unordered_items_match(exp_items, blind_items, allow_plain=True)


def _answers_match(
    expected_list: list[str],
    blind_raw: str,
    *,
    is_choice: bool,
    options: list[tuple[str, str]],
) -> bool:
    blind = str(blind_raw or "").strip()
    if not expected_list or not blind:
        return False

    if is_choice:
        exp_letters = "".join(
            re.sub(r"[\s.．、,，;；]+", "", str(a).strip().upper())
            for a in expected_list
        )
        # Extract leading choice letter if blind solver wrote "B. 10:00" or "选B"
        b_up = blind.upper().strip()
        m_lead = re.match(r"^(?:选|答案[:：]?)?\s*([A-D]{1,4})(?:\s*[.．、:：)\]]|\s|$)", b_up)
        b_letters = m_lead.group(1) if m_lead else re.sub(r"[\s.．、,，;；]+", "", b_up)
        if b_letters == exp_letters:
            return True
        # Also allow matching the exact option text of the single expected choice
        if len(exp_letters) == 1:
            opt_map = {k: t for k, t in options}
            exp_opt_text = opt_map.get(exp_letters, "")
            if exp_opt_text and (
                _normalize_plain_answer(exp_opt_text) == _normalize_plain_answer(blind)
                or _math_values_equivalent(exp_opt_text, blind)
            ):
                return True
        return False

    # Multi-blank pipe-separated or list-based expected answers
    if len(expected_list) > 1 or any("|" in a for a in expected_list):
        exp_parts: list[str] = []
        for a in expected_list:
            exp_parts.extend(p.strip() for p in str(a).split("|") if p.strip())
        if "|" in blind or "｜" in blind:
            pipe_parts = [p.strip() for p in re.split(r"[|｜]+", blind) if p.strip()]
            if len(exp_parts) == len(pipe_parts) and exp_parts:
                if all(_single_part_match(ep, bp) for ep, bp in zip(exp_parts, pipe_parts)):
                    return True
        blind_parts = [p.strip() for p in re.split(r"[|｜;；\n]+", blind) if p.strip()]
        if len(exp_parts) == len(blind_parts) and exp_parts:
            return all(_single_part_match(ep, bp) for ep, bp in zip(exp_parts, blind_parts))

    # Single expected answer (or numbered subparts "(1)...；(2)...")
    exp_joined = " ".join(str(a).strip() for a in expected_list if str(a).strip())
    exp_subs = _split_numbered_subpart_answers(exp_joined)
    blind_subs = _split_numbered_subpart_answers(blind)
    if exp_subs and blind_subs and len(exp_subs) == len(blind_subs):
        if all(
            en == bn and _single_part_match(ev, bv)
            for (en, ev), (bn, bv) in zip(exp_subs, blind_subs)
        ):
            return True

    if _single_part_match(exp_joined, blind):
        return True
    # Clause-by-clause split by semicolon / newline (e.g. "1 <= x < 3; integers: [1, 2]")
    exp_clauses = _split_outside_parens(exp_joined, include_comma=False, include_or=False)
    blind_clauses = _split_outside_parens(blind, include_comma=False, include_or=False)
    if len(exp_clauses) > 1 and len(exp_clauses) == len(blind_clauses):
        if all(_single_part_match(ec, bc) for ec, bc in zip(exp_clauses, blind_clauses)):
            return True
    # Multi-root equation sets like "x1=1, x2=-2" vs "-2或1"
    exp_roots = _split_outside_parens(exp_joined, include_comma=True, include_or=True)
    blind_roots = _split_outside_parens(blind, include_comma=True, include_or=True)
    if _unordered_items_match(exp_roots, blind_roots, allow_plain=False):
        return True
    return False
