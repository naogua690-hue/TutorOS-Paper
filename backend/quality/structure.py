"""Structure for draft check."""
from __future__ import annotations

import re
from backend.quality.patterns import _BARE_NUMBERED_LINE_RE, _CJK_RUN_RE, _LEADING_CN_SEC_RE


def normalize_section_title(title: str) -> str:
    """Strip leading Chinese section numerals such as '一、' or '五、'."""
    t = str(title or "").strip()
    return _LEADING_CN_SEC_RE.sub("", t).strip() or t


def find_inline_blank_residuals(student_text: str) -> list[str]:
    """Return bare numbered lines (e.g. '1. (1)') emitted in rendered student text."""
    return [line.strip() for line in str(student_text or "").splitlines() if _BARE_NUMBERED_LINE_RE.match(line)]


def _norm_leak_text(text: str) -> str:
    t = str(text or "").strip().lower()
    t = re.sub(r"\\(?:mathrm|ce|text|mathbf|mathit|mathbb)\{([^}]*)\}", r"\1", t)
    t = re.sub(r"\\(?:xrightarrow|xleftarrow)(?:\[[^\]]*\])?\{[^}]*\}", "→", t)
    t = re.sub(r"\\xlongequal(?:\[[^\]]*\])?\{[^}]*\}", "=", t)
    t = re.sub(r"\\(?:rightarrow|longrightarrow|to)\b", "→", t)
    t = re.sub(r"\\rightleftharpoons\b", "⇌", t)
    t = re.sub(r"\\(?:uparrow|downarrow)\b", "", t)
    t = re.sub(r"->|⟶|＝", lambda m: "→" if m.group(0) in ("->", "⟶") else "=", t)
    t = re.sub(r"[\s$＄{}^_，,。；;：:、！？!?.．()（）\[\]【】\"'“”‘’↑↓]", "", t)
    return t


def _cjk_len(text: str) -> int:
    return sum(len(seg) for seg in _CJK_RUN_RE.findall(text))
