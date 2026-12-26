"""Delimiters for text parser."""
from __future__ import annotations

from backend.parsing.grammar import _RUBRIC_LEADING_PREFIX_RE


def strip_rubric_prefix(text: str) -> str:
    """Strip one or more leading rubric labels such as '评分：' or '评分标准：'."""
    return _RUBRIC_LEADING_PREFIX_RE.sub("", str(text or "").strip()).strip()


def split_outside_math(text: str, seps: str = "|", *, keep_empty: bool = False) -> list[str]:
    """Split text on delimiters in `seps`, ignoring delimiters inside $...$ / $$...$$ or escaped with '\\'."""
    parts: list[str] = []
    buf: list[str] = []
    in_math: str | None = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt in ("$", "|") or (in_math is None and nxt in seps):
                buf.append(ch)
                buf.append(nxt)
                i += 2
                continue
        if ch == "$":
            if in_math != "$" and i + 1 < n and text[i + 1] == "$":
                if in_math == "$$":
                    in_math = None
                elif in_math is None:
                    in_math = "$$"
                buf.append("$$")
                i += 2
                continue
            if in_math == "$":
                in_math = None
            elif in_math is None:
                in_math = "$"
            buf.append("$")
            i += 1
            continue
        if in_math is None and ch in seps:
            token = "".join(buf)
            if keep_empty or token.strip():
                parts.append(token)
            buf = []
            i += 1
            if not keep_empty:
                while i < n and text[i] in seps:
                    i += 1
            continue
        buf.append(ch)
        i += 1
    token = "".join(buf)
    if keep_empty or token.strip():
        parts.append(token)
    return parts


def _split_answers(raw_val: str) -> list[str]:
    return [part.strip().replace(r"\|", "|") for part in split_outside_math(raw_val)]
