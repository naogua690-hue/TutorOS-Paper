"""Per-version PaperDocument 1.0 issue checker and export preflight planner."""
from __future__ import annotations

from copy import deepcopy
from collections import Counter
from decimal import Decimal
import re
from typing import Any, Callable

from backend.print_rules import estimate_recommended_minutes, is_binary_tf_options, stated_key
from backend.text_parser import KNOWN_SECTION_TYPES


NEAR_DUP_THRESHOLD = 0.65


def stem_similarity(a: str, b: str) -> float:
    """Character bigram Dice coefficient (0..1) on already-normalized strings."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) < 2 or len(b) < 2:
        return 0.0
    bg_a = Counter(a[i : i + 2] for i in range(len(a) - 1))
    bg_b = Counter(b[i : i + 2] for i in range(len(b) - 1))
    overlap = sum((bg_a & bg_b).values())
    total = sum(bg_a.values()) + sum(bg_b.values())
    return (2.0 * overlap / total) if total > 0 else 0.0


def _question_dup_signature(stem: str, options: list[dict[str, Any]] | None) -> str:
    norm_stem = _normalize_stem_for_dup(stem)
    if not norm_stem or len(norm_stem) < 4 or norm_stem.isdigit():
        return ""
    if options and not is_binary_tf_options(options):
        norm_opts = sorted(
            o_norm for o_norm in (_normalize_stem_for_dup(o.get("text") or "") for o in options) if o_norm
        )
        if norm_opts:
            return f"{norm_stem}||{'|'.join(norm_opts)}"
    return norm_stem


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
    "odot", "bigcirc", "square", "Box", "mid",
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
_MULTI_KEY_SEP_RE = re.compile(r"[,，、\s]+")


def _is_valid_multi_choice_answer(ans: str, valid_keys: set[str]) -> bool:
    raw = ans.strip()
    if not raw or not valid_keys:
        return False
    compact = _MULTI_KEY_SEP_RE.sub("", raw)
    if len(compact) < 2:
        return False
    if all(len(k) == 1 for k in valid_keys):
        chars = list(compact)
        return all(ch in valid_keys for ch in chars) and len(set(chars)) == len(chars)
    parts = [p for p in _MULTI_KEY_SEP_RE.split(raw) if p]
    return len(parts) >= 2 and all(p in valid_keys for p in parts) and len(set(parts)) == len(parts)

_OBJECTIVE_QTYPES = {"choice", "true_false"}
_OBJECTIVE_SEC_TYPES = {"choice", "true_false", "cloze", "grammar", "word_bank"}
_LEADING_CN_SEC_RE = re.compile(r"^[一二三四五六七八九十百]+[、.．]\s*")
_NUMBERED_PART_SEC_RE = re.compile(r"[（(][一二三四五六七八九十\d]+[）)]\s*$|第[一二三四五六七八九十\d]+部分")
_SYNONYM_BASIC_SECTION_TITLES: dict[str, dict[str, str]] = {
    "choice": {
        "选择": "choice::single",
        "选择题": "choice::single",
        "单选": "choice::single",
        "单选题": "choice::single",
        "单项选择": "choice::single",
        "单项选择题": "choice::single",
    },
    "fill": {
        "填空": "fill::basic",
        "填空题": "fill::basic",
    },
}


def _section_has_shared_passage(sec: dict[str, Any]) -> bool:
    for grp in sec.get("groups", []):
        if (grp.get("passage_body") or "").strip():
            return True
        if grp.get("word_bank") or grp.get("task_options"):
            return True
    return False


def _basic_dup_section_key(norm_title: str, sec_type: str, has_passage: bool) -> str:
    if has_passage or not norm_title or _NUMBERED_PART_SEC_RE.search(norm_title):
        return ""
    if sec_type == "true_false":
        return "true_false"
    return _SYNONYM_BASIC_SECTION_TITLES.get(sec_type, {}).get(norm_title, "")
_BARE_NUMBERED_LINE_RE = re.compile(
    r"^\s*\d+\s*[.．、]\s*(?:[（(\[]\s*\d+\s*[)）\]]\s*(?:_{2,}|＿{2,})?|_{2,}\s*\d*\s*_{0,}|＿{2,}\s*\d*\s*＿{0,}|\[\[\s*\d+\s*\]\])?\s*$"
)
_INLINE_BLANK_TOKEN_RE = re.compile(
    r"(?:[（(](\d+)[)）]\s*[＿_]{2,}|[＿_]{2,}(\d+)[＿_]{2,}|\[\[(\d+)\]\])"
)
_PINYIN_SAME_STEM_RE = re.compile(r"读音.{0,6}(?:完全)?(?:相同|一致|一样)")
_BRACKET_PINYIN_RE = re.compile(r"[（(]\s*([a-zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü]+)\s*[)）]", re.I)
_DICTATION_HINT_RE = re.compile(r"默写|补写|名句|诗句|上句|下句|古诗文|填句|填入.{0,4}句")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_EQ_HINT_RE = re.compile(r"[=＝→⟶⇌]|->|\\rightarrow|\\xrightarrow|\\rightleftharpoons")
_GENERIC_STOP_ANSWERS = {
    "正确", "错误", "对", "错", "是", "否", "true", "false", "t", "f",
    "以上都是", "以上均正确", "以上说法均正确", "都不正确", "无", "略",
}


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
    t = re.sub(r"\\(?:rightarrow|longrightarrow|to)\b", "→", t)
    t = re.sub(r"\\rightleftharpoons\b", "⇌", t)
    t = re.sub(r"\\(?:uparrow|downarrow)\b", "", t)
    t = re.sub(r"->|⟶|＝", lambda m: "→" if m.group(0) in ("->", "⟶") else "=", t)
    t = re.sub(r"[\s$＄{}^_，,。；;：:、！？!?.．()（）\[\]【】\"'“”‘’↑↓]", "", t)
    return t


def _cjk_len(text: str) -> int:
    return sum(len(seg) for seg in _CJK_RUN_RE.findall(text))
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
    rf"[（(\[【]\s*(?:[^）)\]】；;]*[，,]\s*)?(?:(?:可?得|给|计|占|共(?:计)?|满分(?:为)?|合计|总计)\s*)?(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
)
_AWARD_CLAUSE_RE = re.compile(
    rf"(?:答(?:出|对|到)|写出|列出|列式|写对|算对|正确|完整|给|计|赋|记|(?<![获赢未不少])得)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)
_ALT_CAP_HINT_RE = re.compile(r"任意|任选|任答|最多|至多|最高|封顶|上限|其中[一二两三四五六七八九十\d]+(?:要点|[点条句处个项方面])")
_STEM_SCORING_PROBLEM_RE = re.compile(r"(?:答对|答错|投中|投篮|比赛|得分|胜一?场|负一?场|平一?场).{0,10}\d+(?:\.\d+)?\s*分")
_RUBRIC_ITEM_SCORE_RE = re.compile(
    rf"(?:[（(\[【:：]\s*(?:[^）)\]】；;]*[，,]\s*)?(?:可?得|给|计|占)?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]?$|(?:^|[,，；;\s])(?:可?得|给|计|共)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}|(?<![获赢未不少])得\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[。；;]?$)"
)
_LEADING_QNO_RE = re.compile(r"^\s*(?:第\s*\d+\s*题[：:、.．\s]*|\d+\s*[.．、)）]\s*)")
_TRAILING_EMPTY_PARENS_RE = re.compile(r"(?:[\s\u3000]*[（(][\s\u3000]*[）)])+[\s\u3000]*$")
_STEM_DUP_STRIP_RE = re.compile(r"[\s\u3000$＄，,。．.；;：:、！？!?'\"“”‘’（）()［］\[\]【】《》〈〉「」『』{}…·_＿]+")
_PASSAGE_SLOT_SEC_TYPES = {"cloze", "grammar", "word_bank"}
_PASSAGE_SLOT_AUX_SEC_TYPES = {"fill", "task_reading", "translation"}
_PASSAGE_SLOT_STEM_RE = re.compile(
    r"^(?:"
    r"[（(]?\s*\d{1,3}\s*[)）]?\s*(?:[（(][^()\n（）]{1,30}[)）])?"
    r"|(?:choose\s+the\s+best\s+(?:word|answer|option)|which\s+sentence\s+can\s+be\s+put|fill\s+in\s+(?:the\s+)?blank)\b.*"
    r"|(?:用方框中所给词|根据(?:中文|括号|首字母|所给词|语境)提示|语法填空|选词填空|完形填空|短文填空|词汇运用|单词拼写|填入|空位|第\s*\d+\s*空).*"
    r")$",
    re.I,
)
_WORD_BANK_HEADER_RE = re.compile(
    r"^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$",
    re.I,
)
_ESSAY_GIVEN_SCAFFOLD_CLAIM_RE = re.compile(
    r"(?:(?:邮件|书信|短文|文章|日记|演讲稿|发言稿|通知|信件)?(?:开头(?:和结尾|与结尾|及结尾)?|首句|首尾|信头|开头部分))\s*(?:已|已经)?\s*(?:给出|给好|提供|如下|如下所示|写好)"
)
_ENGLISH_SCAFFOLD_LINE_RE = re.compile(
    r"(?:^|[\n\r：:。])\s*(?:"
    r"(?:Dear|Hi|Hello)\s+[A-Z][A-Za-z.\-']*(?:\s+[A-Z][A-Za-z.\-']*)?\s*[,，!！]?"
    r"|(?:Boys\s+and\s+girls|Ladies\s+and\s+gentlemen|Good\s+(?:morning|afternoon|evening)|My\s+dear\s+friends)\s*[,，!！]?"
    r"|(?:[A-Z][A-Za-z']*(?:\s+[A-Za-z',\-]+){2,}(?:\s*(?:_{2,}|\.{3,}|…{1,2}|[,，.!?]))?)"
    r")",
    re.M,
)


def extract_group_word_bank(grp: dict[str, Any]) -> list[str]:
    """Return word bank items from grp['word_bank'] or fallback-parse from passage_body header."""
    existing = grp.get("word_bank")
    if isinstance(existing, list) and existing:
        return [str(w).strip() for w in existing if str(w).strip()]
    body = str(grp.get("passage_body") or "")
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        m = _WORD_BANK_HEADER_RE.match(s)
        if m:
            raw = m.group(1).strip()
            if re.search(r"[|｜,，、;；\u3000]", raw):
                parts = [p.strip() for p in re.split(r"[|｜,，、;；\u3000]+", raw) if p.strip()]
            else:
                parts = [p.strip() for p in raw.split() if p.strip()]
            return [re.sub(r"^(?:[A-Z]|\d{1,2})\s*[.．、)）]\s*", "", p).strip() for p in parts if p.strip()]
        break
    return []


def _is_passage_blank_placeholder_stem(stem: str, sec_type: str, has_passage: bool) -> bool:
    """Return True when stem is a short blank-slot placeholder inside a shared passage group."""
    if not has_passage:
        return False
    s = _LEADING_QNO_RE.sub("", str(stem or "")).strip()
    if not s:
        return True
    if sec_type in _PASSAGE_SLOT_SEC_TYPES:
        return len(s) <= 60 or bool(_PASSAGE_SLOT_STEM_RE.match(s))
    if sec_type in _PASSAGE_SLOT_AUX_SEC_TYPES:
        return len(s) <= 50 and bool(_PASSAGE_SLOT_STEM_RE.match(s))
    return False


def has_missing_english_essay_scaffold(stem: str, passage_body: str = "") -> bool:
    """Return True when an English writing prompt claims opening/closing is given but omits English scaffold."""
    combined = f"{stem or ''}\n{passage_body or ''}".strip()
    if not combined or not _ESSAY_GIVEN_SCAFFOLD_CLAIM_RE.search(combined):
        return False
    return not bool(_ENGLISH_SCAFFOLD_LINE_RE.search(combined))


def _normalize_stem_for_dup(stem: str) -> str:
    t = _LEADING_QNO_RE.sub("", str(stem or ""))
    t = _TRAILING_EMPTY_PARENS_RE.sub("", t)
    return _STEM_DUP_STRIP_RE.sub("", t).lower()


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


_NESTED_SUBPART_HEAD_RE = re.compile(
    rf"(?:^|[；;\n])\s*第\s*[（(]?[一二三四五六七八九十\d]+[）)]?\s*问\s*[:：]?\s*\d+(?:\.\d+)?\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[:：]?"
)


def _extract_step_scores(text: str, *, allow_bare_award: bool) -> tuple[list[Decimal], list[Decimal], list[Decimal]]:
    """Return (explicit_totals, caps, step_scores) from one text field without double-counting."""
    # P2-05: mask parent subpart header totals ("第（1）问6分：...") when child step points follow, avoiding 6+2+4=12 double-count.
    cleaned = _NESTED_SUBPART_HEAD_RE.sub(" ", text)
    masked, explicit_totals = _mask_spans(cleaned, _EXPLICIT_TOTAL_RE)
    masked, caps = _mask_spans(masked, _CAP_AWARD_RE)
    masked, _ = _mask_spans(masked, _UNIT_SCORE_RE)
    masked, _ = _mask_spans(masked, _DEDUCT_SCORE_RE)
    masked, paren_scores = _mask_spans(masked, _PAREN_SCORE_RE)
    award_scores: list[Decimal] = []
    if allow_bare_award:
        _, award_scores = _mask_spans(masked, _AWARD_CLAUSE_RE)
    return explicit_totals, caps, paren_scores + award_scores


_INLINE_PAREN_SUBTOTAL_RE = re.compile(
    rf"[（(\[【][^）)\]】]*?(?:共(?:计)?|合计|小计)\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}\s*[）)\]】]"
)
_INLINE_SUBPART_HEAD_RE = re.compile(
    rf"^\s*第\s*[（(]?[一二三四五六七八九十\d]+[）)]?\s*问\s*[:：]?\s*(\d+(?:\.\d+)?)\s*分{_SCORE_UNIT_EXCLUDE_FOLLOW}"
)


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
        m_head = _INLINE_SUBPART_HEAD_RE.match(item)
        if m_head:
            val = Decimal(m_head.group(1))
            rub_tagged_count += 1
            rub_item_scores.append(val)
            rub_item_effective_count += 1
            rub_item_effective_sum += val
            continue
        masked_p, p_subs = _mask_spans(item, _INLINE_PAREN_SUBTOTAL_RE)
        if len(p_subs) == 1:
            val = p_subs[0]
            rub_tagged_count += 1
            rub_item_scores.append(val)
            rub_item_effective_count += 1
            rub_item_effective_sum += val
            continue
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
    # Treat multiple subtotals whose sum equals expected (e.g. subpart subtotals in rubric, explanation, or answer) as consistent.
    rub_subtotals_match = len(rub_totals) >= 2 and sum(rub_totals, Decimal("0")) == expected
    expl_subtotals_match = len(expl_totals) >= 2 and sum(expl_totals, Decimal("0")) == expected
    ans_subtotals_match = len(ans_totals) >= 2 and sum(ans_totals, Decimal("0")) == expected
    all_subtotals_match = len(explicit_totals) >= 2 and sum(explicit_totals, Decimal("0")) == expected
    has_matching_total = (
        any(t == expected for t in explicit_totals)
        or rub_subtotals_match
        or expl_subtotals_match
        or ans_subtotals_match
        or all_subtotals_match
    )
    rub_combined_match = (
        len(rubric_items) >= 2
        and rub_item_effective_count == len(rubric_items)
        and rub_item_effective_sum == expected
    )
    checked_totals: list[Decimal] = []
    if not rub_subtotals_match:
        checked_totals.extend(rub_totals)
    if not expl_subtotals_match:
        checked_totals.extend(expl_totals)
    if not ans_subtotals_match:
        checked_totals.extend(ans_totals)
    if not all_subtotals_match:
        for total in checked_totals:
            if total != expected:
                return f"采分点标注总分（{total:g} 分）与题分（{expected:g} 分）不一致，请核对。"

    # 2. Explicit cap / tiered award statements ("最多得X分" / "答出任意2点得X分")
    if all_caps and not has_matching_total and not rub_combined_match and max(all_caps) != expected:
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
    if (
        has_matching_total
        or has_matching_cap
        or rub_combined_match
        or (rub_item_scores and sum(rub_item_scores, Decimal("0")) == expected)
    ):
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

    subject_id = str((doc.get("meta") or {}).get("subject_id") or "").strip().lower()
    is_humanities = subject_id in {"chinese", "english", "social", "zj_social", "history", "politics", "morality"}

    def _check_math_for_subject(text: str) -> list[str]:
        if not text:
            return []
        if is_humanities:
            # Humanities papers may contain plain currency signs ($5) without LaTeX; only check explicit LaTeX spans.
            if "$$" not in text and not re.search(r"\\[A-Za-z]+", text):
                return []
        return check_math_syntax(text)

    if doc.get("unparsed_blocks"):
        for idx, ub in enumerate(doc["unparsed_blocks"]):
            ub_reason = str(ub.get("reason") or "未识别")
            ub_target = ub.get("after_id") or f"unparsed_{idx}"
            if "冲突选项" in ub_reason or "选项冲突" in ub_reason:
                add_issue(
                    "error",
                    "option_conflict",
                    ub_target,
                    "options",
                    f"{ub_reason}（已阻断静默覆盖，请人工核对）",
                )
            add_issue(
                "warning",
                "unparsed_block",
                ub_target,
                "unparsed_blocks",
                f"存在未归位原文（{ub_reason}），不会进入正式试卷。",
            )

    seen_sections: dict[tuple[str, str], tuple[str, str]] = {}
    seen_basic_sections: dict[str, tuple[str, str]] = {}
    all_questions_meta: list[dict[str, Any]] = []
    all_passages: list[tuple[str, str, str, str]] = []  # (grp_id, sec_id, sec_title, norm_passage)
    flagged_bias_sections: set[str] = set()
    choice_stream: list[tuple[str, str, int, str]] = []  # (sec_id, qid, q_no, letter)

    for sec in doc.get("sections", []):
        sec_id = sec["id"]
        sec_type = sec.get("section_type", "general")
        sec_title = sec.get("title") or ""
        norm_title = normalize_section_title(sec_title)
        sec_key = (norm_title, sec_type)
        has_passage = _section_has_shared_passage(sec)
        basic_key = _basic_dup_section_key(norm_title, sec_type, has_passage)
        if norm_title and not (norm_title == "普通题组" and sec_type == "general"):
            dup_info = seen_sections.get(sec_key) or (seen_basic_sections.get(basic_key) if basic_key else None)
            if dup_info is not None:
                first_id, first_title = dup_info
                add_issue(
                    "warning",
                    "duplicate_section",
                    sec_id,
                    "title",
                    f"大题“{sec_title}”（题型 {sec_type}）与“{first_title}”同题型重复拆分，建议归位合并（首次出现：{first_id}）。",
                )
            else:
                seen_sections[sec_key] = (sec_id, sec_title)
                if basic_key:
                    seen_basic_sections[basic_key] = (sec_id, sec_title)
        if sec_type not in KNOWN_SECTION_TYPES:
            add_issue(
                "warning",
                "unknown_section_type",
                sec_id,
                "section_type",
                f"未识别的大题题型“{sec_type}”，请确认。",
            )

        sec_choice_letters: list[tuple[str, int, str]] = []

        for grp in sec.get("groups", []):
            grp_id = grp["id"]
            passage = grp.get("passage_body") or ""
            grp_questions = grp.get("questions", [])
            if passage.strip():
                all_passages.append((grp_id, sec_id, sec_title, _norm_leak_text(passage)))
                if sec_type in ("cloze", "grammar") and grp_questions:
                    blank_nums = {
                        int(m.group(1) or m.group(2) or m.group(3))
                        for m in _INLINE_BLANK_TOKEN_RE.finditer(passage)
                    }
                    if len(blank_nums) < len(grp_questions):
                        add_issue(
                            "warning",
                            "missing_inline_blanks",
                            grp_id,
                            "passage_body",
                            f"大题“{sec_title}”短文仅检测到 {len(blank_nums)} 个内联空位，少于小题数（{len(grp_questions)}），可能存在未挖空泄答，请补齐 (1)____…({len(grp_questions)})____。",
                            group_id=grp_id,
                        )
            for err_msg in _check_math_for_subject(passage):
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
                        for err_msg in _check_math_for_subject(o.get("text") or ""):
                            add_issue("error", "broken_math", qid, "options", f"第 {q_no} 题选项 {o['key']} 公式异常：{err_msg}", q_no, grp_id)
                    if answers:
                        valid_keys = set(keys)
                        for ans in answers:
                            ans_text = str(ans)
                            if ans_text.strip() not in valid_keys and not _is_valid_multi_choice_answer(ans_text, valid_keys):
                                add_issue("error", "invalid_answer_key", qid, "answers", f"第 {q_no} 题答案“{ans}”不在选项 {sorted(valid_keys)} 中", q_no, grp_id)
                    if len(options) >= 2 and _PINYIN_SAME_STEM_RE.search(stem):
                        opt_pinyin_lists = [
                            [p.lower() for p in _BRACKET_PINYIN_RE.findall(str(o.get("text") or ""))]
                            for o in options
                        ]
                        if all(len(ps) >= 2 and len(set(ps)) == 1 for ps in opt_pinyin_lists):
                            add_issue(
                                "warning",
                                "pinyin_all_same_options",
                                qid,
                                "options",
                                f"第 {q_no} 题询问读音相同，但全部 {len(options)} 个选项所标括号拼音各自完全相同，疑似干扰项拼音误标导致多解/全对，请核对。",
                                q_no,
                                grp_id,
                            )
                elif q.get("qtype") == "choice" and sec_type != "true_false":
                    add_issue("error", "missing_options", qid, "options", f"第 {q_no} 题为选择题但缺少选项", q_no, grp_id)

                # Math checks on stem, answers, explanation, subparts
                for err_msg in _check_math_for_subject(stem):
                    add_issue("error", "broken_math", qid, "stem", f"第 {q_no} 题题干公式异常：{err_msg}", q_no, grp_id)
                for ans in answers:
                    for err_msg in _check_math_for_subject(ans):
                        add_issue("error", "broken_math", qid, "answers", f"第 {q_no} 题答案公式异常：{err_msg}", q_no, grp_id)
                for err_msg in _check_math_for_subject(q.get("explanation") or ""):
                    add_issue("warning", "broken_math", qid, "explanation", f"第 {q_no} 题解析公式异常：{err_msg}", q_no, grp_id)
                if (
                    options
                    and len(answers) == 1
                    and str(answers[0]).strip().upper() in {"A", "B", "C", "D"}
                    and (q.get("explanation") or "").strip()
                ):
                    sk = stated_key(q.get("explanation") or "")
                    ans_letter = str(answers[0]).strip().upper()
                    if sk is not None and sk != ans_letter:
                        add_issue(
                            "warning",
                            "explanation_answer_mismatch",
                            qid,
                            "explanation",
                            f"第 {q_no} 题解析结论指向选项 {sk}，与答案键 {ans_letter} 不一致，请核对。",
                            q_no,
                            grp_id,
                        )
                for p in subparts:
                    for err_msg in _check_math_for_subject(p.get("stem") or ""):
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
                    rubric_lines = q.get("rubric") or []
                    rubric_warn = _check_scoring_text_consistency(
                        expected=pts,
                        stem=stem,
                        answers=answers,
                        explanation=q.get("explanation") or "",
                        rubric=rubric_lines,
                    )
                    if rubric_warn:
                        add_issue("warning", "rubric_score_mismatch", qid, "rubric", f"第 {q_no} 题：{rubric_warn}", q_no, grp_id)
                    elif rubric_lines and pts > 0:
                        from backend.to_material import _parse_explicit_rubric_points, extract_explicit_line_score
                        explicit_items = [extract_explicit_line_score(line) for line in rubric_lines]
                        if any(v is not None for v in explicit_items) and _parse_explicit_rubric_points(rubric_lines, pts) is None:
                            add_issue(
                                "warning",
                                "rubric_render_conflict",
                                qid,
                                "rubric",
                                f"第 {q_no} 题：评分要点含显式分值但无法与题分（{pts:g} 分）唯一对齐，渲染将隐藏左侧自动均分以避免双口径冲突。",
                                q_no,
                                grp_id,
                            )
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

                # Collect metadata for soft whole-paper checks (cross-question leak & choice bias)
                qtype = (q.get("qtype") or "").strip().lower()
                all_questions_meta.append({
                    "q_no": q_no,
                    "id": qid,
                    "sec_id": sec_id,
                    "grp_id": grp_id,
                    "sec_type": sec_type,
                    "qtype": qtype,
                    "has_passage": bool(passage),
                    "stem": stem,
                    "options": options,
                    "answers": answers,
                    "subparts": subparts,
                    "media": q.get("media") or [],
                    "grp_media": grp.get("media") or [],
                })
                if options and len(answers) == 1 and answers[0].strip().upper() in tuple("ABCDEFGH"):
                    letter = answers[0].strip().upper()
                    sec_choice_letters.append((qid, q_no, letter))
                    choice_stream.append((sec_id, qid, q_no, letter))

        # Non-blocking warning: all >=4 single-choice questions in the same section share the exact same answer letter
        if len(sec_choice_letters) >= 4 and len({ltr for _, _, ltr in sec_choice_letters}) == 1:
            same_letter = sec_choice_letters[0][2]
            flagged_bias_sections.add(sec_id)
            add_issue(
                "warning",
                "choice_answer_bias",
                sec_id,
                "answers",
                f"大题“{sec_title}”共 {len(sec_choice_letters)} 道选择题答案全为 {same_letter}，建议适当打散选项顺序。",
            )

    # Non-blocking warning: >=4 consecutive single-choice questions share the same answer letter
    run_start = 0
    while run_start < len(choice_stream):
        run_end = run_start + 1
        while run_end < len(choice_stream) and choice_stream[run_end][3] == choice_stream[run_start][3]:
            run_end += 1
        run_len = run_end - run_start
        if run_len >= 4:
            first_sec, first_qid, first_no, letter = choice_stream[run_start]
            last_no = choice_stream[run_end - 1][2]
            if first_sec not in flagged_bias_sections:
                add_issue(
                    "warning",
                    "choice_answer_bias",
                    first_qid,
                    "answers",
                    f"第 {first_no}–{last_no} 题连续 {run_len} 道选择题答案均为 {letter}，建议检查答案分布。",
                    first_no,
                )
        run_start = run_end

    # Non-blocking warning: duplicate or near-duplicate (>= 0.65) question stems across the paper
    seen_stems: dict[str, int] = {}
    seen_sigs: list[tuple[int, str, str]] = []  # (q_no, norm_stem, dup_sig)
    for qm in all_questions_meta:
        if _is_passage_blank_placeholder_stem(qm["stem"], qm["sec_type"], bool(qm.get("has_passage"))):
            continue
        norm_stem = _normalize_stem_for_dup(qm["stem"])
        if not norm_stem or len(norm_stem) < 4 or norm_stem.isdigit():
            continue
        dup_sig = _question_dup_signature(qm["stem"], qm["options"])
        if norm_stem in seen_stems:
            first_no = seen_stems[norm_stem]
            add_issue(
                "warning",
                "duplicate_stem",
                qm["id"],
                "stem",
                f"第 {qm['q_no']} 题与第 {first_no} 题题干归一化后完全重复，请核对。",
                qm["q_no"],
                qm["grp_id"],
            )
            continue
        matched_near = None
        if dup_sig and len(norm_stem) >= 6:
            for prev_no, prev_stem, prev_sig in seen_sigs:
                if abs(len(dup_sig) - len(prev_sig)) > max(len(dup_sig), len(prev_sig)) * 0.55:
                    continue
                sim = stem_similarity(dup_sig, prev_sig)
                if sim >= NEAR_DUP_THRESHOLD:
                    matched_near = (prev_no, sim)
                    break
        if matched_near is not None:
            prev_no, sim = matched_near
            add_issue(
                "warning",
                "duplicate_stem",
                qm["id"],
                "stem",
                f"第 {qm['q_no']} 题与第 {prev_no} 题高度相似（相似度 {int(round(sim * 100))}%），疑似近义重复，请核对。",
                qm["q_no"],
                qm["grp_id"],
            )
        seen_stems[norm_stem] = qm["q_no"]
        seen_sigs.append((qm["q_no"], norm_stem, dup_sig))

    # Non-blocking warning: workload duration calibration check
    meta_minutes = (doc.get("meta") or {}).get("minutes")
    if not (isinstance(meta_minutes, int) and not isinstance(meta_minutes, bool) and 0 < meta_minutes <= 600):
        from backend.print_rules import extract_duration_minutes
        meta_minutes = extract_duration_minutes(str((doc.get("meta") or {}).get("title") or ""))
    if isinstance(meta_minutes, int) and not isinstance(meta_minutes, bool) and 0 < meta_minutes <= 600:
        rec_low, rec_high = estimate_recommended_minutes(doc)
        if meta_minutes < rec_low - 5:
            add_issue(
                "warning",
                "duration_underestimated",
                (doc.get("meta") or {}).get("id") or "paper",
                "minutes",
                f"卷面建议时长 {meta_minutes} 分钟可能偏紧（按题型与字数估算建议约 {rec_low}–{rec_high} 分钟），请核对。",
            )

    # Non-blocking warning: cross-question answer leak detection (06/08/09 patterns)
    seen_leaks: set[tuple[str, str]] = set()

    def _add_leak(qid: str, target_tag: str, msg: str, q_no: int, grp_id: str) -> None:
        key = (qid, target_tag)
        if key in seen_leaks:
            return
        seen_leaks.add(key)
        add_issue("warning", "cross_question_leak", qid, "answers", msg, q_no, grp_id)

    for qm in all_questions_meta:
        q_no = qm["q_no"]
        qid = qm["id"]
        grp_id = qm["grp_id"]
        options = qm["options"]
        answers = [str(a).strip() for a in qm["answers"] if str(a).strip()]
        if not answers and qm["subparts"]:
            answers = [
                str(a).strip()
                for p in qm["subparts"]
                for a in (p.get("answers") or [])
                if str(a).strip()
            ]
        if not answers:
            continue

        is_dictation = bool(_DICTATION_HINT_RE.search(qm["stem"]))

        # 1) Choice question answer text leaked verbatim in another group's passage (06 pattern)
        if options and len(answers) == 1:
            ans_key = answers[0].upper()
            correct_opt = next((o for o in options if str(o.get("key", "")).upper() == ans_key), None)
            if correct_opt:
                c_raw = str(correct_opt.get("text") or "").strip()
                c_norm = _norm_leak_text(c_raw)
                if c_norm and c_norm not in _GENERIC_STOP_ANSWERS and (
                    _cjk_len(c_norm) >= 4 or (len(c_norm) >= 10 and not c_norm.isdigit())
                ):
                    distractor_norms = [
                        _norm_leak_text(o.get("text") or "")
                        for o in options
                        if str(o.get("key", "")).upper() != ans_key
                    ]
                    for p_grp_id, p_sec_id, p_sec_title, p_norm in all_passages:
                        if p_grp_id == grp_id or not p_norm:
                            continue
                        if c_norm in p_norm and not any(d and d in p_norm for d in distractor_norms):
                            _add_leak(
                                qid,
                                f"passage:{p_grp_id}",
                                f"第 {q_no} 题正确选项“{c_raw[:24]}”疑似直接出现在其他大题“{p_sec_title}”材料中，可能存在跨题泄答。",
                                q_no,
                                grp_id,
                            )
            continue

        # 2) Non-choice answer clause leaked verbatim in another group's passage (08/06 patterns)
        for ans in answers:
            if ans.lower() in _GENERIC_STOP_ANSWERS:
                continue
            clauses = [c.strip() for c in re.split(r"[；;。，,\n|]+", ans) if c.strip()]
            # Also check the full answer normalized
            candidates = [ans, *clauses]
            min_cjk = 4 if is_dictation else 5
            for cand in candidates:
                c_norm = _norm_leak_text(cand)
                if not c_norm or c_norm in _GENERIC_STOP_ANSWERS:
                    continue
                if _cjk_len(c_norm) < min_cjk:
                    continue
                for p_grp_id, p_sec_id, p_sec_title, p_norm in all_passages:
                    if p_grp_id == grp_id or not p_norm:
                        continue
                    if c_norm in p_norm:
                        _add_leak(
                            qid,
                            f"passage:{p_grp_id}",
                            f"第 {q_no} 题参考答案“{cand[:28]}”疑似直接出现在其他大题“{p_sec_title}”选段/材料中，可能存在跨题泄答。",
                            q_no,
                            grp_id,
                        )
                        break

        # 3) Chemical/math equation answer appearing in another question's options or answer (09 pattern)
        for ans in answers:
            if not _EQ_HINT_RE.search(ans):
                continue
            eq_norm = _norm_leak_text(ans)
            if len(eq_norm) < 6 or not any(op in eq_norm for op in ("=", "→", "⇌")):
                continue
            for other in all_questions_meta:
                if other["id"] == qid:
                    continue
                matched_opt = False
                for opt in other["options"]:
                    opt_norm = _norm_leak_text(opt.get("text") or "")
                    if opt_norm and (eq_norm == opt_norm or (len(eq_norm) >= 8 and eq_norm in opt_norm)):
                        _add_leak(
                            qid,
                            f"opt:{other['id']}",
                            f"第 {q_no} 题参考答案表达式“{ans[:32]}”直接出现在第 {other['q_no']} 题选项中，可能存在跨题泄答。",
                            q_no,
                            grp_id,
                        )
                        matched_opt = True
                        break
                if matched_opt:
                    continue
                other_answers = [str(a).strip() for a in other["answers"] if str(a).strip()]
                for sp in other["subparts"]:
                    other_answers.extend(str(a).strip() for a in (sp.get("answers") or []) if str(a).strip())
                for o_ans in other_answers:
                    if not _EQ_HINT_RE.search(o_ans):
                        continue
                    o_norm = _norm_leak_text(o_ans)
                    if o_norm and eq_norm == o_norm and other["q_no"] > q_no:
                        _add_leak(
                            qid,
                            f"ans:{other['id']}",
                            f"第 {q_no} 题与第 {other['q_no']} 题参考答案方程式相同（{ans[:32]}），可能存在重复泄答。",
                            q_no,
                            grp_id,
                        )
                        break

    # P1-04: Non-blocking cross-question proper-noun answer keyword leak check (earlier stem leaks later answer).
    _STOP_PROPER = {"正确", "错误", "材料", "经济", "社会", "发展", "历史", "文化", "影响", "原因", "意义", "制度", "政策", "国家", "中国", "作用", "体现", "说明"}
    for i, later in enumerate(all_questions_meta):
        later_answers = [str(a).strip() for a in later["answers"] if str(a).strip()]
        if later["options"] and len(later_answers) == 1:
            ans_key = later_answers[0].upper()
            c_opt = next((o for o in later["options"] if str(o.get("key", "")).upper() == ans_key), None)
            later_tokens = [str(c_opt.get("text") or "").strip()] if c_opt else []
        else:
            later_tokens = [
                tok.strip()
                for ans in later_answers
                for tok in re.split(r"[；;。，,、|\n]+", ans)
                if tok.strip()
            ]
        for tok in later_tokens:
            if tok in _GENERIC_STOP_ANSWERS or tok in _STOP_PROPER:
                continue
            cjk_tok = "".join(_CJK_RUN_RE.findall(tok))
            if not (3 <= len(cjk_tok) <= 8) or cjk_tok != re.sub(r"[\s。，,；;：:、！？!?.]+", "", tok):
                continue
            for earlier in all_questions_meta[:i]:
                if earlier["grp_id"] == later["grp_id"]:
                    continue
                if cjk_tok in (earlier["stem"] or ""):
                    _add_leak(
                        earlier["id"],
                        f"later_kw:{later['id']}:{cjk_tok}",
                        f"第 {earlier['q_no']} 题题干直接包含第 {later['q_no']} 题答案关键词“{cjk_tok}”，可能存在跨题泄答。",
                        earlier["q_no"],
                        earlier["grp_id"],
                    )

    # P1-04/P1-07: Non-blocking reading frequency check (quoted AND unquoted frequency assertions).
    _FREQ_CLAIM_RE = re.compile(r"(?:两|三|多|几|反复)[次处遍][^。！？\n]{0,16}?[“\"「]([^”\"」]{1,8})[”\"」]")
    _UNQUOTED_FREQ_RE = re.compile(r"(?:多次|反复|屡次|两次|三次)(?:写到|提到|出现|描绘|刻画|提及)")
    raw_passage_by_grp: dict[str, str] = {
        grp["id"]: (grp.get("passage_body") or "")
        for sec in doc.get("sections", [])
        for grp in sec.get("groups", [])
        if (grp.get("passage_body") or "").strip()
    }
    for qm in all_questions_meta:
        raw_p = raw_passage_by_grp.get(qm["grp_id"])
        if not raw_p:
            continue
        paras = [ln.strip() for ln in re.split(r"\n+", raw_p) if ln.strip()]
        stem_str = qm["stem"] or ""
        matched_quoted = False
        for m in _FREQ_CLAIM_RE.finditer(stem_str):
            matched_quoted = True
            kw = m.group(1).strip()
            if not kw:
                continue
            hit_paras = sum(1 for p in paras if kw in p)
            if hit_paras < 2:
                add_issue(
                    "warning",
                    "reading_frequency_mismatch",
                    qm["id"],
                    "stem",
                    f"第 {qm['q_no']} 题设问提及多次/两次出现“{kw}”，但原文仅在 {hit_paras} 个自然段中找到该词，请核对原文依据。",
                    qm["q_no"],
                    qm["grp_id"],
                )
        if not matched_quoted and _UNQUOTED_FREQ_RE.search(stem_str):
            add_issue(
                "warning",
                "reading_frequency_mismatch",
                qm["id"],
                "stem",
                f"第 {qm['q_no']} 题设问含“多次写到/反复出现”等频次断言，请复核原文实际出现段数（避免伪频次前提）。",
                qm["q_no"],
                qm["grp_id"],
            )

    # P1-05: Non-blocking essay vs modern reading topic/imagery overlap soft check.
    reading_focus_parts: list[str] = []
    for sec in doc.get("sections", []):
        st = (sec.get("section_type") or "").lower()
        if st == "reading" or "现代文" in (sec.get("title") or ""):
            for grp in sec.get("groups", []):
                pb = (grp.get("passage_body") or "").strip()
                if pb:
                    p_lines = [ln.strip() for ln in pb.splitlines() if ln.strip()]
                    if p_lines:
                        reading_focus_parts.append(p_lines[0])
                        reading_focus_parts.append(p_lines[-1])
                for rq in grp.get("questions", []):
                    reading_focus_parts.append(rq.get("stem") or "")
    reading_focus_text = "\n".join(reading_focus_parts)
    if reading_focus_text:
        _ESSAY_TOPIC_RE = re.compile(r"(?:以|围绕|就)\s*[“\"「《]([^”\"」》]{1,6})[”\"」》]\s*(?:为|作)(?:话题|题目|题|主题)")
        for qm in all_questions_meta:
            if qm["sec_type"] == "writing" or qm["qtype"] == "writing":
                for tm in _ESSAY_TOPIC_RE.finditer(qm["stem"] or ""):
                    topic = tm.group(1).strip()
                    if topic and topic in reading_focus_text:
                        add_issue(
                            "warning",
                            "essay_reading_theme_overlap",
                            qm["id"],
                            "stem",
                            f"第 {qm['q_no']} 题作文话题“{topic}”直接出现在同卷现代文阅读标题/尾段/题干中，建议更换独立题材避免剧透阅读主旨。",
                            qm["q_no"],
                            qm["grp_id"],
                        )

    # P1-10: Non-blocking physics light-rope direction conflict soft check (P2-06: strict same-clause matching).
    for qm in all_questions_meta:
        q_stem = qm["stem"] or ""
        if "绳" not in q_stem:
            continue
        # Parse explicit relative positions across the stem (e.g. "A在右、B在左")
        a_right = bool(re.search(r"(?<![A-Za-z])A\s*在\s*右|(?<![A-Za-z])B\s*在\s*左", q_stem))
        a_left = bool(re.search(r"(?<![A-Za-z])A\s*在\s*左|(?<![A-Za-z])B\s*在\s*右", q_stem))
        b_right = bool(re.search(r"(?<![A-Za-z])B\s*在\s*右|(?<![A-Za-z])A\s*在\s*左", q_stem))
        b_left = bool(re.search(r"(?<![A-Za-z])B\s*在\s*左|(?<![A-Za-z])A\s*在\s*右", q_stem))
        clauses = [c.strip() for c in re.split(r"[，,；;。！？!?]+", q_stem) if c.strip()]
        conflict = False
        for cl in clauses:
            pull_a_left = bool(re.search(r"向左(?:拉|拽|施力作用?于)\s*A(?![A-Za-z])", cl))
            pull_a_right = bool(re.search(r"向右(?:拉|拽|施力作用?于)\s*A(?![A-Za-z])", cl))
            pull_b_left = bool(re.search(r"向左(?:拉|拽|施力作用?于)\s*B(?![A-Za-z])", cl))
            pull_b_right = bool(re.search(r"向右(?:拉|拽|施力作用?于)\s*B(?![A-Za-z])", cl))
            if (a_right and not a_left and pull_a_left) or (a_left and not a_right and pull_a_right):
                conflict = True
                break
            if (b_right and not b_left and pull_b_left) or (b_left and not b_right and pull_b_right):
                conflict = True
                break
        if conflict:
            add_issue(
                "warning",
                "physics_rope_direction",
                qm["id"],
                "stem",
                f"第 {qm['q_no']} 题疑似轻绳连接体牵引方向与物块左右位置冲突（轻绳只能拉不能推），请核对物理可行性。",
                qm["q_no"],
                qm["grp_id"],
            )

    # Dangling figure & table reference checks (respecting explicit negation like "无须配图").
    from backend.stem_verifier import (
        _has_bound_table,
        _stem_requires_diagram,
        _stem_requires_table,
    )
    for qm in all_questions_meta:
        sub_text = " ".join(str(sp.get("stem") or "") for sp in (qm.get("subparts") or []))
        q_text = f"{qm.get('stem') or ''}\n{sub_text}".strip()
        raw_p = raw_passage_by_grp.get(qm["grp_id"], "")
        media = [*(qm.get("media") or []), *(qm.get("grp_media") or [])]
        for part in qm.get("subparts") or []:
            media.extend(part.get("media") or [])
        has_img = any(
            m.get("type") == "image" and m.get("asset_id")
            and not str(m.get("alt") or "").lstrip().startswith("【教师解析图】")
            and (has_asset is None or has_asset(m["asset_id"]))
            for m in media
        )
        if not has_img and (_stem_requires_diagram(q_text) or _stem_requires_diagram(raw_p)):
            add_issue(
                "warning",
                "dangling_figure_ref",
                qm["id"],
                "media",
                f"第 {qm['q_no']} 题提及图示/下图，但本题与共享材料均未附图片，请补图或改为纯文字情境。",
                qm["q_no"],
                qm["grp_id"],
            )
        q_shim = {"stem": qm.get("stem") or "", "subparts": qm.get("subparts") or [], "media": qm.get("media") or []}
        g_shim = {"passage_body": raw_p, "media": qm.get("grp_media") or []}
        if (_stem_requires_table(q_text) or _stem_requires_table(raw_p)) and not _has_bound_table(q_shim, g_shim):
            add_issue(
                "warning",
                "dangling_table_ref",
                qm["id"],
                "media",
                f"第 {qm['q_no']} 题提及表格/如下表，但本题与共享材料均未附表格数据，请补表或改写。",
                qm["q_no"],
                qm["grp_id"],
            )

    # Classical Chinese sentence-break punctuation leak check (warning).
    _BREAK_PUNCT_RE = re.compile(r"[，。；、！？：]")
    for qm in all_questions_meta:
        stem_str = qm.get("stem") or ""
        if "断句" not in stem_str:
            continue
        opts = qm.get("options") or []
        sample_opt = next((str(o.get("text") or "") for o in opts if "/" in str(o.get("text") or "")), "")
        if not sample_opt:
            continue
        raw_p = raw_passage_by_grp.get(qm["grp_id"], "")
        if not raw_p:
            continue
        plain_chars = re.sub(r"[\s/，。；、！？：:“”‘’《》〈〉（）()\"'·—…]+", "", sample_opt)
        if len(plain_chars) < 6:
            continue
        gap = r"[\s，。；、！？：:“”‘’《》〈〉（）()\"'·—…]*"
        pat = re.compile(gap.join(re.escape(ch) for ch in plain_chars))
        m_span = pat.search(raw_p)
        if m_span and _BREAK_PUNCT_RE.search(m_span.group(0)):
            add_issue(
                "warning",
                "classical_punctuation_leak",
                qm["id"],
                "passage_body",
                f"第 {qm['q_no']} 题文言断句目标句在原文中仍带标点，可能泄答，请去掉目标句标点。",
                qm["q_no"],
                qm["grp_id"],
            )

    # English essay scaffold missing check (deterministic single-question P1 warning)
    subject_id = str((doc.get("meta") or {}).get("subject_id") or "").strip().lower()
    for qm in all_questions_meta:
        if qm["sec_type"] != "writing" and qm["qtype"] != "writing":
            continue
        raw_p = raw_passage_by_grp.get(qm["grp_id"], "")
        if subject_id == "english" or re.search(r"英语|英文|笔友|词数\s*\d+|words", qm["stem"], re.I):
            if has_missing_english_essay_scaffold(qm["stem"], raw_p):
                add_issue(
                    "warning",
                    "essay_scaffold_missing",
                    qm["id"],
                    "stem",
                    f"第 {qm['q_no']} 题作文题干声明「开头/结尾已给出」，但题干中未包含实际英文开头句（脚手架缺失），请补全英文开头句或删去该表述。",
                    qm["q_no"],
                    qm["grp_id"],
                )

    errors = [i for i in issues if i["level"] == "error"]
    warnings = [i for i in issues if i["level"] == "warning"]
    return {
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
        "question_count": q_no,
        "total_score": _num(total_score),
    }


_UNREADY_P0_CODE_MAP = {
    "dangling_figure_ref": "missing_diagram",
    "dangling_table_ref": "missing_table",
    "option_conflict": "option_conflict",
}


def collect_unready_p0_items(
    doc: dict[str, Any],
    *,
    report: dict[str, Any] | None = None,
    has_asset: Callable[[str], bool] | None = None,
) -> list[dict[str, Any]]:
    """Collect single-question P0 unready items (missing diagram/table or option conflict)."""
    rep = report if report is not None else check_paper(doc, has_asset=has_asset)
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for issue in rep.get("issues") or []:
        raw_code = str(issue.get("code") or "")
        mapped = _UNREADY_P0_CODE_MAP.get(raw_code)
        if not mapped:
            continue
        qid = str(issue.get("entity_id") or "")
        key = (qid, mapped)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "question_id": qid,
                "question_no": issue.get("question_no"),
                "code": mapped,
                "raw_code": raw_code,
                "group_id": issue.get("group_id"),
                "message": str(issue.get("message") or ""),
            }
        )
    items.sort(key=lambda x: (x["question_no"] if isinstance(x.get("question_no"), int) else 10**9, x["code"]))
    return items


def plan_export(
    doc: dict[str, Any],
    *,
    has_asset: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Build export preflight summary: skipped questions/groups, renumbering, new total, and filtered doc."""
    report = check_paper(doc, has_asset=has_asset)
    errors = report["errors"]
    unready_items = collect_unready_p0_items(doc, report=report)
    unready_question_ids = list(dict.fromkeys(item["question_id"] for item in unready_items if item["question_id"]))
    unready_question_nos = sorted(
        {int(item["question_no"]) for item in unready_items if isinstance(item.get("question_no"), int)}
    )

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
        "unready_items": unready_items,
        "unready_question_ids": unready_question_ids,
        "unready_question_nos": unready_question_nos,
        "filtered_doc": filtered,
    }
