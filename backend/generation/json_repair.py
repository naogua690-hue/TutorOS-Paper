"""Json repair for structured."""
from __future__ import annotations

import json
import re


def _strip_json_fences_and_bounds(raw: str) -> str:
    text = str(raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```\s*$", "", text)
    first = text.find("{")
    last = text.rfind("}")
    if first >= 0 and last > first:
        return text[first : last + 1]
    return text


def _skip_ws(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and text[pos] in " \t\r\n":
        pos += 1
    return pos


def _is_valid_json_string_close(text: str, quote_pos: int, stack: list[str], is_key: bool) -> bool:
    """Decide whether `"` at quote_pos terminates the current JSON string or is an unescaped inner quote."""
    nxt_pos = _skip_ws(text, quote_pos + 1)
    if nxt_pos >= len(text):
        return True
    nxt = text[nxt_pos]
    if is_key:
        return nxt == ":"
    if nxt in ("}", "]"):
        return True
    if nxt == ":":
        return False
    if nxt == ",":
        after_comma = _skip_ws(text, nxt_pos + 1)
        if after_comma >= len(text):
            return True
        ac = text[after_comma]
        container = stack[-1] if stack else ""
        if container == "{":
            if ac == "}":
                return True
            if ac != '"':
                return False
            k = after_comma + 1
            while k < len(text):
                ch = text[k]
                if ch == "\\":
                    k += 2
                    continue
                if ch == '"':
                    colon_pos = _skip_ws(text, k + 1)
                    return colon_pos < len(text) and text[colon_pos] == ":"
                if ch in "\r\n":
                    return False
                k += 1
            return False
        if container == "[":
            return ac in ('"', "{", "[", "-", "]", "t", "f", "n") or ac.isdigit()
        return True
    return False


def _repair_json_text(text: str) -> str:
    """Deterministically escape unescaped inner quotes/control chars and drop trailing commas in LLM JSON."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    is_key = False
    expect_key = False
    stack: list[str] = []

    while i < n:
        ch = text[i]
        if in_str:
            if ch == "\\":
                if i + 1 < n:
                    out.append(ch)
                    out.append(text[i + 1])
                    i += 2
                    continue
                out.append("\\\\")
                i += 1
                continue
            if ch == "\n":
                out.append("\\n")
                i += 1
                continue
            if ch == "\r":
                out.append("\\r")
                i += 1
                continue
            if ch == "\t":
                out.append("\\t")
                i += 1
                continue
            if ch == '"':
                if _is_valid_json_string_close(text, i, stack, is_key):
                    out.append('"')
                    in_str = False
                    is_key = False
                else:
                    out.append('\\"')
                i += 1
                continue
            out.append(ch)
            i += 1
            continue

        if ch == "{":
            stack.append("{")
            expect_key = True
            out.append(ch)
        elif ch == "[":
            stack.append("[")
            expect_key = False
            out.append(ch)
        elif ch in ("}", "]"):
            j = len(out) - 1
            while j >= 0 and out[j] in (" ", "\t", "\r", "\n"):
                j -= 1
            if j >= 0 and out[j] == ",":
                out.pop(j)
            if stack:
                stack.pop()
            expect_key = bool(stack and stack[-1] == "{")
            out.append(ch)
        elif ch == ":":
            expect_key = False
            out.append(ch)
        elif ch == ",":
            expect_key = bool(stack and stack[-1] == "{")
            out.append(ch)
        elif ch == '"':
            in_str = True
            is_key = expect_key
            out.append(ch)
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _loads_json_tolerant(raw: str) -> dict:
    """Parse LLM JSON strictly first, falling back to deterministic repair for unescaped quotes/newlines/trailing commas."""
    cleaned = _strip_json_fences_and_bounds(raw)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return json.loads(_repair_json_text(cleaned))
