"""Requirements for structured."""
from __future__ import annotations

import re


_CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _parse_cn_or_digit(raw):
    raw = str(raw or "").strip()
    if raw.isdigit():
        return int(raw)
    if raw in _CN_NUM:
        return _CN_NUM[raw]
    if raw.startswith("十") and len(raw) == 2 and raw[1] in _CN_NUM:
        return 10 + _CN_NUM[raw[1]]
    return None


def _norm_compare(text):
    t = re.sub(r"^\d+\s*[.．、]\s*", "", str(text or ""))
    t = re.sub(r"_{2,}", " ", t)
    t = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", " ", t).lower()
    return re.sub(r"\s+", " ", t).strip()


def extract_teacher_requirement(prompt):
    """Isolate raw teacher requirement text from an assembled 4-part prompt."""
    if not isinstance(prompt, str):
        return ""
    for marker in ("【本次教师原话（最高优先）】", "【本次教师原话，最高优先】"):
        if marker in prompt:
            tail = prompt.split(marker, 1)[1]
            if "\n【教师原话结束】" in tail:
                return tail.split("\n【教师原话结束】", 1)[0].strip()
            return re.split(r"\n+【[二三四]、", tail, maxsplit=1)[0].strip()
    if "【一、本次命题规格】" in prompt:
        return ""
    if "【二、学科实操硬红线】" in prompt or "【四、严格输出协议】" in prompt:
        return ""
    return prompt.strip()


_NON_QUESTION_NOUN_PREFIX_RE = re.compile(
    r"^(?:人|名|位|次|种|点|条|处|页|张|份|本|天|年|月|周|行|句|字|词|组|篇|套|倍|层|段|步|类|个?人|个?学生|个?老师|个?选项|个?步骤|个?原因|个?条件|个?方面|个?要点)"
)
_ITEM_COUNT_WITH_UNIT_RE = re.compile(
    r"(?<!每)(?<!第)([一二两三四五六七八九十\d]{1,2})\s*(?:道|个)\s*(?:小)?([^\s，,、；;。+＋（）()]{0,10})"
)
_INLINE_SUB_COUNT_RE = re.compile(
    r"(?<!每)(?<!第)([一二两三四五六七八九十\d]{1,2})\s*(?:小?问|空)(?![格白间中])"
)
_PAREN_SUB_COUNT_RE = re.compile(
    r"[（(]\s*(?:共|含)?\s*([一二两三四五六七八九十\d]{1,2})\s*(?:道|个)?\s*(?:小)?(?:题|空|问)\s*[）)]"
)
_TOTAL_COUNT_RE = re.compile(
    r"(?<!每)(?<!本篇)(?<!每篇)(?<!其中)共(?:输出|出|有|计)?\s*([一二两三四五六七八九十\d]{1,3})\s*(?:道|个|小题)?\s*(?:小)?(?:题|练习)"
)


def _extract_clause_question_count(clause):
    """Extract the question count represented by one clause of a compound prompt, or None."""
    # Quantities within one task (e.g. 每题有两个独立空) do not add questions.
    if re.match(r"^(?:每(?:道|小)?题|每(?:小?问|空))", clause):
        return None
    inner = _PAREN_SUB_COUNT_RE.findall(clause)
    if len(inner) == 1:
        val = _parse_cn_or_digit(inner[0])
        if val and 1 <= val <= 100:
            return val
    # Check explicit "N 道/个 [question-like]" (prefer last when preceded by container like "1篇阅读3道简答题")
    item_matches = []
    for m in _ITEM_COUNT_WITH_UNIT_RE.finditer(clause):
        tail = m.group(2) or ""
        if tail and _NON_QUESTION_NOUN_PREFIX_RE.match(tail) and not re.match(r"句型|词形|字词|词汇|句子改写", tail):
            continue
        # Skip bare "N个" unless followed by a question/exercise noun
        unit_char = clause[m.end(1) : m.end(1) + 2].strip()
        if unit_char.startswith("个") and not re.search(r"题|练习|问|空|写作|写话|作文|修改|选择|单选|多选|填空|判断|简答|解答|计算|证明|翻译|分析|探究", tail):
            continue
        val = _parse_cn_or_digit(m.group(1))
        if val and 1 <= val <= 100:
            item_matches.append(val)
    if item_matches:
        return item_matches[-1]
    inline_total = _TOTAL_COUNT_RE.findall(clause)
    if len(inline_total) == 1:
        val = _parse_cn_or_digit(inline_total[0])
        if val and 1 <= val <= 100:
            return val
    sub_matches = _INLINE_SUB_COUNT_RE.findall(clause)
    if len(sub_matches) == 1:
        val = _parse_cn_or_digit(sub_matches[0])
        if val and 1 <= val <= 100:
            return val
    return None


def _split_top_level_clauses(text):
    """Split requirement clauses on common list separators while keeping parentheses intact."""
    parts = []
    buf = []
    depth = 0
    for ch in text:
        if ch in "（(":
            depth += 1
        elif ch in "）)" and depth > 0:
            depth -= 1
        if depth == 0 and ch in "+＋、,，;；。":
            seg = "".join(buf).strip()
            if seg:
                parts.append(seg)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def detect_requested_count(raw_requirement):
    """Extract an unambiguous total question count ONLY from raw teacher requirement text."""
    text = extract_teacher_requirement(raw_requirement)
    if not text:
        return None
    # Strip duration/word/sentence specifications so they are never confused with question counts.
    cleaned = re.sub(r"\d+\s*(?:分钟|小时|min(?:utes?)?|个?单词|词|words?|字|个?句子|句)", " ", text, flags=re.I)

    # 1. Explicit total count expression outside parentheses and not attached to a passage clause
    # (e.g. "共 6 题" / "共输出 6 题", but NOT "含1篇阅读理解共3题、2道选择题").
    clauses = _split_top_level_clauses(cleaned)
    total_matches = []
    for clause in clauses:
        unparen_clause = re.sub(r"[（(][^（）()]*[）)]", " ", clause)
        if re.search(r"[一二两三四五六七八九十\d]\s*篇", unparen_clause):
            continue
        total_matches.extend(_TOTAL_COUNT_RE.findall(unparen_clause))
    if len(total_matches) == 1:
        val = _parse_cn_or_digit(total_matches[0])
        if val and 1 <= val <= 100:
            return val

    # A nested illustration quota is a subset. A range or an unnumbered
    # question category makes the total unknown even if other counts are exact.
    cleaned = re.sub(r"[（(]\s*(?:其中|带|配|至少)[^（）()]*[）)]", "", cleaned)
    clauses = _split_top_level_clauses(cleaned)
    if re.search(r"[一二两三四五六七八九十\d]\s*(?:到|至|[-~～–])\s*[一二两三四五六七八九十\d]+\s*(?:道|题|个?小?问|空)", cleaned):
        return None
    for clause in clauses:
        if re.match(r"^(?:每(?:道|小)?题|均为|全为|全部|都是|题型为|不含|不要|不用|不出|不考)", clause):
            continue
        if re.search(r"(?:选择题|填空题|判断题|计算题|解答题|探究题|应用题|分析题|默写|写作|作文)\s*$", clause) and not re.search(
            r"[一二两三四五六七八九十\d]+\s*(?:道|个|篇|题|空)", clause
        ):
            return None

    # 2. Compound breakdown joined by '+' / '＋' / '、' / '，' / '；'
    # (e.g. "1 篇阅读（3 题）+ 1 篇语法填空（5 空）+ 1 道短写作", "含2道病句修改、1篇课外阅读3道简答题、1道写话")
    if len(clauses) >= 2:
        item_counts = []
        has_incomplete_passage = False
        for clause in clauses:
            cnt = _extract_clause_question_count(clause)
            if cnt is not None:
                item_counts.append(cnt)
            elif re.search(r"[一二两三四五六七八九十\d]\s*篇", clause):
                has_incomplete_passage = True
        if len(item_counts) == 1 and not has_incomplete_passage and re.search(r"每(?:道|小)?题", cleaned):
            return item_counts[0]
        if len(item_counts) >= 2:
            if has_incomplete_passage:
                return None
            subtotal = sum(item_counts)
            if 1 <= subtotal <= 100:
                return subtotal
        # If there are multiple breakdown clauses mentioning a passage without count, don't grab a single sub-item.
        if has_incomplete_passage:
            return None

    # 3. Single standalone count expression ("6 题" / "6道题" / "四道小练习")
    if len(clauses) == 1:
        cnt = _extract_clause_question_count(clauses[0])
        if cnt is not None:
            return cnt
    standalone_patterns = [
        r"(?:出|给|来|做|用)\s*([一二两三四五六七八九十\d]{1,2})\s*(?:道|个)(?:小)?(?:练习|题|填空|选择|简答|解答)",
        r"(?<![篇组大\d])([一二两三四五六七八九十\d]{1,2})\s*道(?:小)?(?:题|练习|填空|选择|简答|解答)",
        r"(?:^|[，,；;。、\s])(\d{1,2})\s*题(?=[，,；;。、\s]|$)",
    ]
    found_single = []
    for pattern in standalone_patterns:
        matches = re.findall(pattern, cleaned)
        if len(matches) == 1:
            val = _parse_cn_or_digit(matches[0])
            if val and 1 <= val <= 100:
                found_single.append(val)
    if len(found_single) == 1:
        return found_single[0]
    if found_single and len(set(found_single)) == 1:
        return found_single[0]
    return None
