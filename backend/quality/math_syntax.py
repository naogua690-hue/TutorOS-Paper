"""Math syntax for draft check."""
from __future__ import annotations

import re
from backend.quality.patterns import _FORBIDDEN_TEX_MACROS, _KNOWN_TEX_COMMANDS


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

        # Check commands (ignore LaTeX row break '\\' immediately before a variable like '\\x')
        for m in re.finditer(r"(?<!\\)\\([A-Za-z]+)", seg):
            cmd = m.group(1)
            if cmd in _FORBIDDEN_TEX_MACROS:
                errors.append(f"禁止执行的宏命令 \\{cmd}")
            elif cmd not in _KNOWN_TEX_COMMANDS:
                errors.append(f"未知的公式命令 \\{cmd}")
    return errors
