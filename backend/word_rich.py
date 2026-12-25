"""Shared Word rendering for question text and author-supplied inline math."""
import re

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from backend.math_omml import equation, normalize_degree_notation


_MARKUP = re.compile(r"(?<!\\)\$\$([^\n$]+)\$\$|(?<![\\$])\$([^\n$]+?)(?<!\\)\$|<em-dot>([^<\n]+)</em-dot>")


_BIND_BLANK_CLUE = re.compile(r"(_{2,})[ \t]+([（(][^()\n（）]{1,40}[)）])")


def _bind_blank_clues(text: str) -> str:
    """Keep blanks bound to immediately following parenthetical clues across line wraps."""
    def _glue(match: re.Match) -> str:
        clue = match.group(2)
        if len(clue) <= 24:
            clue = clue.replace(" ", "\u00a0")
        return f"{match.group(1)}\u00a0{clue}"

    return _BIND_BLANK_CLUE.sub(_glue, text)


_CHEM_ISOLATED_SCRIPT_RE = re.compile(
    r"(?<![\\$A-Za-z0-9])"
    r"(?P<coef>\d*)"
    r"(?P<body>"
    r"(?:[A-Za-z()]*\$"
    r"(?:[_^](?:\{[^{}]+\}|[A-Za-z0-9+\-]+))+"
    r"(?:\\(?:uparrow|downarrow))?\$)+"
    r"[A-Za-z()]*"
    r")"
)
_INLINE_SCRIPT_PIECE_RE = re.compile(
    r"\$((?:[_^](?:\{[^{}]+\}|[A-Za-z0-9+\-]+))+(?:\\(?:uparrow|downarrow))?)\$"
)


def _normalize_isolated_scripts(text: str) -> str:
    """Merge chemical/identifier isolated sub/superscript spans like KMnO$_4$ or CO$_2\\uparrow$ into valid math."""
    if not text or "$" not in text or ("_" not in text and "^" not in text):
        return text

    def _merge(match: re.Match) -> str:
        coef = match.group("coef")
        body = match.group("body")
        # Guard against capturing an unbalanced outer '(' or ')' adjacent to the formula.
        leading = ""
        trailing = ""
        while body.startswith("(") and body.count("(") > body.count(")"):
            leading += "("
            body = body[1:]
        while body.endswith(")") and body.count(")") > body.count("("):
            trailing = ")" + trailing
            body = body[:-1]
        if not body or "$" not in body:
            return match.group(0)
        # Require at least one letter or ')' right before the first script span.
        first_dollar = body.find("$")
        if first_dollar == 0:
            return match.group(0)
        merged = _INLINE_SCRIPT_PIECE_RE.sub(lambda m: m.group(1), body)
        # Single lowercase letter with simple subscript/superscript (e.g. a$_1$, x$_n$) stays italic math.
        if re.fullmatch(r"[a-z][_^{}A-Za-z0-9+\-]+", merged) and r"\uparrow" not in merged and r"\downarrow" not in merged:
            return f"{leading}{coef}${merged}${trailing}"
        # Chemistry formulas: wrap letter/paren runs in \mathrm{...} so element symbols stay upright.
        latex = re.sub(
            r"\\[A-Za-z]+|[A-Za-z()]+",
            lambda m: m.group(0) if m.group(0).startswith("\\") else r"\mathrm{" + m.group(0) + "}",
            merged,
        )
        return f"{leading}{coef}${latex}${trailing}"

    return _CHEM_ISOLATED_SCRIPT_RE.sub(_merge, text)


_PLAIN_CHEM_ARROW_RE = re.compile(
    r"(?P<lhs>(?:[0-9]*[A-Z][A-Za-z0-9()·]*[↑↓]?(?:\s*\+\s*[0-9]*[A-Z][A-Za-z0-9()·]*[↑↓]?)*))\s*"
    r"(?:--(?P<c1>[^-\n]{0,20})-->|==(?P<c2>[^=\n]{0,20})==>|——(?P<c3>[^—\n]{0,20})——>)\s*"
    r"(?P<rhs>(?:[0-9]*[A-Z][A-Za-z0-9()·]*[↑↓]?(?:\s*\+\s*[0-9]*[A-Z][A-Za-z0-9()·]*[↑↓]?)*))"
)
_PLAIN_CHEM_TOKEN_RE = re.compile(r"(?P<coef>\d*)(?P<formula>[A-Z][A-Za-z0-9()·]*)(?P<arrow>[↑↓]?)")
_MATH_SPAN_SPLIT_RE = re.compile(r"(\$\$[^\n$]+\$\$|\$[^\n$]+\$)")


def _chem_token_to_latex(match: re.Match) -> str:
    coef = match.group("coef")
    formula = match.group("formula")
    arrow = match.group("arrow")
    # Convert digits immediately following an element letter or ')' to subscripts.
    subbed = re.sub(r"([A-Za-z)])(\d+)", lambda m: f"{m.group(1)}_{{{m.group(2)}}}" if len(m.group(2)) > 1 else f"{m.group(1)}_{m.group(2)}", formula)
    latex = re.sub(r"[A-Za-z()·]+", lambda m: r"\mathrm{" + m.group(0) + "}", subbed)
    tail = r"\uparrow" if arrow == "↑" else (r"\downarrow" if arrow == "↓" else "")
    return f"{coef}{latex}{tail}"


def _normalize_plain_chem_equations(text: str) -> str:
    """Convert plain-text chemical equations like '2KMnO4 --加热--> K2MnO4 + MnO2 + O2↑' into inline LaTeX."""
    if not text or ("-->" not in text and "==>" not in text and "——>" not in text):
        return text

    def _conv(match: re.Match) -> str:
        lhs = _PLAIN_CHEM_TOKEN_RE.sub(_chem_token_to_latex, match.group("lhs").strip())
        rhs = _PLAIN_CHEM_TOKEN_RE.sub(_chem_token_to_latex, match.group("rhs").strip())
        cond = (match.group("c1") or match.group("c2") or match.group("c3") or "").strip()
        if cond:
            arrow_tex = r"\xrightarrow{\text{" + cond + "}}"
        else:
            arrow_tex = r"\rightarrow"
        return f"${lhs} {arrow_tex} {rhs}$"

    parts = _MATH_SPAN_SPLIT_RE.split(text)
    for idx in range(0, len(parts), 2):
        parts[idx] = _PLAIN_CHEM_ARROW_RE.sub(_conv, parts[idx])
    return "".join(parts)


def rich_text(paragraph, text, *, bold=False, blank_width=None, blank_widths=None, blank_cursor=None):
    """Keep unsupported notation visible and render supported spans as native Office Math."""
    text = normalize_degree_notation(text)
    text = _normalize_plain_chem_equations(_normalize_isolated_scripts(text))
    def _next_blank(_match):
        if blank_widths and blank_cursor is not None:
            idx = blank_cursor[0]
            blank_cursor[0] = idx + 1
            if idx < len(blank_widths):
                return "_" * max(5, min(32, int(blank_widths[idx])))
        return "_" * blank_width

    def plain(value, *, dotted=False):
        if not value:
            return
        value = value.replace(r"\$", "$")
        if blank_width is not None or blank_widths:
            value = re.sub(r"_{2,}", _next_blank, value)
            value = _bind_blank_clues(value)
        run = paragraph.add_run(value)
        if bold:
            run.bold = True
        if dotted:
            marker = OxmlElement("w:em")
            marker.set(qn("w:val"), "underDot")
            run._r.get_or_add_rPr().append(marker)

    end = 0
    for match in _MARKUP.finditer(text):
        plain(text[end:match.start()])
        if match[3] is not None:
            plain(match[3], dotted=True)
        else:
            try:
                paragraph._p.append(equation(match[1] or match[2]))
            except ValueError:
                plain(match[0])
        end = match.end()
    plain(text[end:])
    return paragraph


def add_rich(doc, text, style=None, **options):
    return rich_text(doc.add_paragraph(style=style), text, **options)


def displayed_width(text):
    text = normalize_degree_notation(text)
    text = _MARKUP.sub(lambda m: m[3] or re.sub(r"\\[A-Za-z]+|[{}]", "", m[1] or m[2]), text)
    return sum(10.5 if ord(char) > 255 else (9.5 if char in "WM@#%" else
               7.6 if char.isupper() else 5.8 if char not in " il.,'" else 3) for char in text)
