"""Rich for render word."""
from __future__ import annotations

import re
from backend.docx_helpers import normalize_degree_notation, normalize_option
from backend.math_omml import stack_legacy_fractions


_BARE_LATEX_CMD_RE = re.compile(
    r"\\(?:sin|cos|tan|cot|theta|alpha|beta|gamma|mu|pi|frac|dfrac|tfrac|sqrt|cdot|times|pm|le|leq|ge|geq|ne|neq|mathrm|text)\b"
)
_BARE_LATEX_SPAN_RE = re.compile(
    r"(?:[A-Za-z0-9_{}^()+\-*/=]*\\[A-Za-z]+(?:\{(?:[^{}]|\{[^{}]*\})*\})*)+"
    r"(?:[A-Za-z0-9_{}^()+\-*/=]|\\[A-Za-z]+(?:\{(?:[^{}]|\{[^{}]*\})*\})*)*"
)
_RANGE_WRAP_RE = re.compile(r"(\d+)\s*([—–~～-])\s*(\d+)(\s*[字分词题秒项条个]?)")


def _keep_ranges_together(text: str) -> str:
    """Prevent line breaks inside numeric ranges like '100—200 字' in student stems."""
    if not text:
        return text
    return _RANGE_WRAP_RE.sub(
        lambda m: f"{m.group(1)}\u2060{m.group(2)}\u2060{m.group(3)}"
        + (f"\u00a0{m.group(4).strip()}" if m.group(4).strip() else m.group(4)),
        text,
    )


def _wrap_bare_latex(text: str) -> str:
    """Wrap undelimited LaTeX math fragments (e.g. mg\\cos\\theta) in $...$ without touching already-delimited spans."""
    if not text or "\\" not in text:
        return text
    parts = re.split(r"((?<!\\)\$\$[^\n$]+\$\$|(?<![\\$])\$[^\n$]+?(?<!\\)\$)", text)
    for i in range(0, len(parts), 2):
        seg = parts[i]
        if "\\" not in seg:
            continue
        def _wrap(m: re.Match) -> str:
            tok = m.group(0)
            if not _BARE_LATEX_CMD_RE.search(tok):
                return tok
            return "$" + tok + "$"
        parts[i] = _BARE_LATEX_SPAN_RE.sub(_wrap, seg)
    return "".join(parts)


def _native(text: str, style: dict) -> str:
    """Format unambiguous unmarked formulae as well as delimited math."""
    text = normalize_degree_notation(text)
    text = _wrap_bare_latex(text)
    arg = r"\{(?:[^{}\n$]|\{[^{}\n$]*\})+\}"
    text = re.sub(
        r"(?<!\\)\${1,2}[^$\n]+\${1,2}|(?<!\\)\\(?:frac" + arg + arg + r"|mathrm" + arg + r")",
        lambda m: m[0] if m[0].startswith("$") else "$" + m[0] + "$",
        text,
    )
    if not style.get("equations"):
        return text

    def math(source: str) -> str:
        source = re.sub(r"\\mathrm\{\s*\^\{?\\circ\}?\s*C\}", "℃", source)
        source = re.sub(r"\\?\^\s*(?:\{\s*\\circ\s*\}|\\circ\b)", "°", source)
        if source.strip() in ("°", "℃"):
            return source.strip()
        source = re.sub(r"_{3,}", lambda m: r"\text{＿＿＿＿}", source)
        if style.get("chemistry"):
            source = re.sub(
                r"\\mathrm\{((?:[A-Z][a-z]?\d*)+)\}",
                lambda m: r"\ce{" + m[1] + "}" if re.search(r"\d", m[1]) else m[0],
                source,
            )
            source = re.sub(
                r"(?<![\\A-Za-z{])((?:[A-Z][a-z]?\d*){2,})(?![A-Za-z}])",
                lambda m: r"\ce{" + m[0] + "}" if re.search(r"\d", m[0]) else m[0],
                source,
            )
            source = re.sub(
                r"(?<=\d)\s*(m/s|km/h|kg|cm|mm|kW|kJ|mL|[gmsVAWJN])\b",
                lambda m: r"\,\mathrm{" + m[1] + "}",
                source,
            )
        source = re.sub(r"\\(?:left|right)(?=[()\[\]])", "", source)
        source = re.sub(r"(?<!\\)\b(sin|cos|tan|log|ln)(?=\s|[({])", r"\\\1", source)
        return "$" + stack_legacy_fractions(source) + "$"

    def convert(m):
        raw = m[0]
        if raw.startswith("$"):
            return math(raw.strip("$"))
        if re.fullmatch(r"[A-Za-z]_(?:\{[A-Za-z0-9']{1,3}\}|\d{1,2}|[A-Z][0-9]?)", raw):
            base, sub = raw.split("_", 1)
            sub_body = sub if sub.startswith("{") else "{" + sub + "}"
            return "$" + base + "_" + sub_body + "$"
        return normalize_option(raw, chemistry=style.get("chemistry", False))

    return re.sub(
        r"(?<!\\)\${1,2}[^$\n]+\${1,2}"
        r"|(?<![a-zA-Z0-9_\\.·⋅/^])[a-zA-Z0-9]+/[1-9][0-9]*(?![a-zA-Z0-9_.·⋅/^Ω℃°])"
        r"|(?<![a-zA-Z0-9_\\])(?:[A-Za-z]_(?:\{[A-Za-z0-9']{1,3}\}|\d{1,2}|[A-Z][0-9]?)|"
        r"[A-Za-z0-9]+\^-?\d+|(?:√|sqrt)\d+|(?:[A-Z][a-z]?[₀-₉\d]*){1,5}[₀-₉\d]+)(?![a-zA-Z0-9_])",
        convert,
        text,
    )
