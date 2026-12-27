"""Numbered blanks share one identity from generation through printing."""
from __future__ import annotations

import re
from dataclasses import dataclass

TOKEN = re.compile(r"[（(]\s*(\d{1,4})\s*[)）]\s*[_＿]{2,}|[_＿]{2,}(\d{1,4})[_＿]{2,}|\[\[\s*(\d{1,4})\s*\]\]")
_CLUE = re.compile(r"\s*[（(]\s*([^()\n（）]{1,40}?)\s*[)）]")
_ONE = re.compile(r"每空(?:只|仅)?(?:填|限填|填入|限)?(?:一|1)(?:个)?(?:单)?词|one word (?:only )?(?:per|in each) (?:blank|gap)", re.I)
_OPEN = re.compile(r"回答|简述|写出理由|说明理由|[?？]|answer the question", re.I)
_TEACHER = re.compile(r"^(?:参考答案|答案(?:与|及)?解析|答案汇总|评分标准|听力(?:录音稿?|原文|材料|稿)|录音稿)(?:[与及和、].{1,18}|[（(].{1,20}[）)]|稿)?[：:]?$")


def teacher_boundary(doc):
    """A standalone answer key is unsafe even when it was parsed into student fields."""
    for sec in doc.get("sections", []):
        title = str(sec.get("title") or "").strip(" \t*#")
        title = re.sub(r"^[一二三四五六七八九十\d]+[、.．]\s*", "", title)
        if _TEACHER.fullmatch(title):
            return sec["id"]
        for group in sec.get("groups") or []:
            for text in [group.get("passage_body"), *(q.get("stem") for q in group.get("questions") or [])]:
                if any(_TEACHER.fullmatch(line.strip(" *#\t")) for line in (text or "").splitlines()):
                    return group["id"]
    return None


def number(match):
    return int(next(x for x in match.groups() if x))


def clue_after(text, end):
    m = _CLUE.match(text, end)
    return re.sub(r"[\s,，]+", " ", m[1].strip()).casefold() if m else ""


@dataclass(frozen=True)
class Slots:
    body: str
    # local zero-based question index -> source number and clue
    entries: dict[int, tuple[int, str]]
    errors: tuple[str, ...]


def resolve(body: str, questions: list, first: int, kind: str) -> Slots:
    """Remove only redundant tail markers. A real missing or conflicting clue stays visible."""
    matches = list(TOKEN.finditer(body))
    n = len(questions)
    nums = [number(m) for m in matches]
    if not nums or not n:
        return Slots(body, {}, ())
    # Single-question multi-blank passage (e.g. grammar fill stored as 1 question with N answers and (1)..(N) blanks)
    if (
        n == 1
        and len(matches) > 1
        and kind in {"cloze", "grammar", "word_bank", "fill"}
        and len(questions[0].get("answers") or []) > 1
        and nums == list(range(1, len(matches) + 1))
    ):
        return Slots(body, {}, ())
    base = first if first in nums and all(first <= x < first+n for x in nums) else 1
    entries = {}
    errors = []
    for m in matches:
        raw = number(m)
        idx = raw - base
        clue = clue_after(body, m.end())
        tail = not body[m.end():].strip(" \r\n\t。.")
        if not 0 <= idx < n:
            errors.append(f"空号 {raw} 超出本组范围")
            continue
        q = questions[idx]
        stem = str(q.get("stem") or "")
        if (tail and not clue and idx == n - 1 and len(entries) == n - 1 and kind == "task_reading"
                and not q.get("options") and _OPEN.search(stem) and not TOKEN.search(stem)):
            body = body[:m.start()].rstrip()
            continue
        if idx in entries:
            if tail and not clue and len(entries) == n:
                body = body[:m.start()].rstrip()
                continue
            errors.append(f"空号 {raw} 重复")
            continue
        entries[idx] = (raw, clue)
    if kind in {"cloze", "grammar", "word_bank", "fill", "task_reading"}:
        for i, (raw, clue) in entries.items():
            stem = str(questions[i].get("stem") or "").strip()
            t = TOKEN.match(stem)
            if not t:
                continue
            if number(t) not in (i + 1, i + first):
                errors.append(f"空号 {raw} 与小题标号 {number(t)} 不符")
            prompt = clue_after(stem, t.end())
            if clue and prompt and prompt != clue:
                errors.append(f"空号 {raw} 的提示词与小题不符")
    if kind in {"cloze", "grammar", "word_bank"} and list(entries) != sorted(entries):
        errors.append("空号顺序与题目顺序不符")
    return Slots(body, entries, tuple(errors))


def grammar_hint(stem, entry=None):
    token = TOKEN.search(stem)
    clue = entry[1] if entry else ""
    if not clue and token:
        clue = clue_after(stem, token.end())
    return bool(re.fullmatch(r"[a-z][a-z'’ /-]*", clue, re.I))


def direction_for(kind, direction, questions, slots, first=1):
    """Calibrate scoped instructions, leaving unrelated text and explicit task constraints intact."""
    if kind == "grammar" and _ONE.search(direction) and not re.search(r"无提示(?:词)?(?:的空)?每空", direction):
        if any(grammar_hint(str(q.get("stem") or ""), slots.entries.get(i)) and
               any(len(str(a).split()) > 1 for a in (q.get("answers") or [q.get("answer", "")]))
               for i, q in enumerate(questions)):
            direction = _ONE.sub("无提示词的空只填一词，有提示词的空可填多词", direction)
    if kind == "task_reading" and first > 1:
        def renumber(m):
            i = int(m[1]) - 1
            if i not in slots.entries and 0 <= i < len(questions) and _OPEN.search(questions[i].get("stem") or ""):
                return f"第{first+i}题"
            return m[0]
        direction = re.sub(r"第\s*(\d+)\s*题", renumber, direction)
    if slots.entries and re.search(r"(?:一|1)项多余", direction):
        pools = [q.get("options") or [] for i, q in enumerate(questions) if i in slots.entries]
        if (len(pools) >= 3 and len(pools[0]) == len(pools)
                and all(pool == pools[0] for pool in pools)):
            keys = [str((q.get("answers") or [q.get("answer", "")])[0]).strip().upper()
                    for i, q in enumerate(questions) if i in slots.entries]
            if set(keys) == set("ABCDEFGH"[:len(pools)]):
                direction = re.sub(r"[，,]?(?:其中)?有?(?:一|1)项多余", "", direction)
    return direction


def exceeds_limit(kind, title, direction, stem, answers, entry=None):
    if not answers or not all(re.fullmatch(r"[A-Za-z'’ -]+", a.strip()) for a in answers):
        return False
    if kind == "grammar" and grammar_hint(stem, entry):
        return False
    if not (_ONE.search(direction) or re.search(r"单词拼写|首字母填空", title)):
        return False
    count = len(re.findall(r"[_＿]{2,}", stem)) or int(entry is not None)
    return count > 0 and sum(len(a.split()) for a in answers) > count


def cloze_collision(body, entry, q):
    """Detect a provable repeated article at a filled boundary. Do not rank synonyms."""
    if not entry:
        return False
    opts = q.get("options") or []
    key = str((q.get("answers") or [q.get("answer")])[0]).strip().upper()
    if not re.fullmatch("[A-H]", key) or ord(key)-65 >= len(opts):
        return False
    opt = opts[ord(key)-65]
    words = (opt.get("text", "") if isinstance(opt, dict) else str(opt)).lower().split()
    if not words or words[-1] not in {"a", "an", "the"}:
        return False
    m = next((m for m in TOKEN.finditer(body) if number(m) == entry[0]), None)
    return bool(m and re.match(r"\s+" + words[-1] + r"\b", body[m.end():], re.I))
