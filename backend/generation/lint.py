"""Lint for structured."""
from __future__ import annotations

import re
from backend.generation.requirements import _norm_compare


_HINT_LEAK_RE = re.compile(r"(?:方法|解题|作答)?提示\s*[:：]")
_TENSE_NAME_RE = re.compile(
    r"一般过去时|过去进行时|现在完成时|一般现在时|一般将来时|过去完成时|现在进行时|被动语态"
)
_EN_TENSE_NAME_RE = re.compile(
    r"\b(?:past\s+(?:continuous|progressive|simple|perfect)|simple\s+(?:past|present|future)|"
    r"present\s+(?:continuous|progressive|simple|perfect)|future\s+(?:continuous|simple|tense)|"
    r"passive\s+voice)\b",
    re.I,
)
_WRITING_BE_ING_LEAK_RE = re.compile(
    r"\b(?:was|were)\s+(?:not\s+)?(?!morning\b|evening\b|something\b|anything\b|everything\b|nothing\b|"
    r"boring\b|interesting\b|exciting\b|amazing\b|surprising\b|spring\b|king\b|ring\b|thing\b)[a-z]{2,}ing\b",
    re.I,
)
_ANCHOR_FINGERPRINTS = (
    "when i arrive at the station my friend wait for me at the gate",
    "tom go to the library every saturday",
    "mia enjoys reading every friday she go to the quiet corner",
    "mia loves reading every friday she go to the quiet corner",
    "the library open at 8 00 a m every weekday",
)


def lint_student_question(number, stem, kind="general", instruction="", *, title="", raw_requirement=""):
    """Zero-cost rule-based non-blocking anti-leak checks returning separate warning strings."""
    issues = []
    text = str(stem or "")
    instr = str(instruction or "")
    norm_stem = _norm_compare(text)
    norm_instr = _norm_compare(instr)

    if _HINT_LEAK_RE.search(text):
        issues.append(f"第 {number} 题学生题面含教学提示（“提示：”），建议移入教师解析。")

    if kind in {"fill", "grammar", "choice", "word_bank"}:
        if _TENSE_NAME_RE.search(text) or _TENSE_NAME_RE.search(instr):
            issues.append(f"第 {number} 题学生题面或说明直接点名时态/语态名称，可能泄题。")
        if _EN_TENSE_NAME_RE.search(text) or _EN_TENSE_NAME_RE.search(instr):
            issues.append(f"第 {number} 题学生题面或说明含英文时态/语态名称，可能泄题。")
    elif kind == "writing":
        if _EN_TENSE_NAME_RE.search(instr) or _EN_TENSE_NAME_RE.search(text):
            issues.append(f"第 {number} 题写作说明或题干含英文时态/语态点名，可能泄题。")
        leak = _WRITING_BE_ING_LEAK_RE.search(instr) or _WRITING_BE_ING_LEAK_RE.search(text)
        if leak:
            issues.append(f"第 {number} 题写作说明或题干直接露出目标结构“{leak.group(0)}”，可能泄题。")

    if norm_stem:
        for fp in _ANCHOR_FINGERPRINTS:
            if fp in norm_stem:
                issues.append(f"第 {number} 题疑似照抄提示词示范锚点例句，请替换为原创情境。")
                break

    if norm_instr and norm_stem and len(min(norm_instr, norm_stem, key=len)) >= 18:
        if norm_instr == norm_stem or norm_instr in norm_stem or norm_stem in norm_instr:
            issues.append(f"第 {number} 题大题说明与题干高度重复，建议精简避免冗余。")

    blanks = len(re.findall(r"_{2,}", text))
    blank_lines = sum(1 for line in text.splitlines() if re.search(r"_{2,}", line))
    if kind in {"fill", "grammar"} and (blanks >= 4 or blank_lines >= 3):
        issues.append(f"第 {number} 题包含 {blanks} 个空（{blank_lines} 行），疑似将多道小题合并为一题。")

    if title:
        raw_req = str(raw_requirement or "")
        for m in _TENSE_NAME_RE.finditer(str(title)):
            if m.group(0) not in raw_req:
                issues.append(f"卷头标题“{title}”直接点名“{m.group(0)}”，隐性诊断建议改用中性主题标题。")
                break
        else:
            for m in _EN_TENSE_NAME_RE.finditer(str(title)):
                if m.group(0).lower() not in raw_req.lower():
                    issues.append(f"卷头标题“{title}”含英文语法点名“{m.group(0)}”，隐性诊断建议改用中性主题标题。")
                    break

    return issues


def equation_warning(stem, answer):
    if "=" not in stem or "方程" not in stem:
        return
    try:
        from backend.math_verify import equation_answer_error
        return equation_answer_error(stem, answer.split("|"))
    except (ImportError, RuntimeError, ValueError, ArithmeticError):
        # Optional checker. An unsupported expression is not a verified answer.
        return None


def repeated_boundary(stem, answer):
    # Compare only aligned blanks. Never rewrite an answer on a word match.
    tails = re.split(r"_{2,}", stem)[1:]
    answers = answer.split("|")
    if len(tails) != len(answers):
        return False
    for tail, part in zip(tails, answers):
        words = part.lower().split()
        suffix = re.match(r"\s*(?:\([^()]*\)\s*)?([A-Za-z]+)\b", tail)
        if len(words) > 1 and suffix and words[-1] == suffix[1].lower():
            return True
    return False
