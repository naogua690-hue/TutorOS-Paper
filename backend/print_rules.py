"""Print contract shared by the prompt compiler, native Word and the Typst projection."""
from collections import Counter
from random import Random
from math import ceil
import re


# Millimetres for measures, points for text. Values are copied to the resolved spec.
_COMMON = dict(version=2, binding=False, body_pt=12, line_pt=21, gap_pt=4, answer_mm=9,
               margin_x_mm=18, margin_y_mm=20,
               solution_lines=5, writing_lines=12, indent=0, columns=4,
               title_pt=16, section_pt=14, article_pt=13, direction_pt=11)
_OVERRIDES = {
    "chinese": dict(indent=2, numbered_paragraphs=True, writing_lines=24, solution_lines=3),
    "english": dict(indent=2, cloze_grid=True, writing_lines=12, solution_lines=3),
    "math": dict(equations=True, solution_lines=7, working=True),
    "science": dict(equations=True, chemistry=True, solution_lines=6, working=True),
    "zj_science": dict(equations=True, chemistry=True, solution_lines=6, working=True),
    "chemistry": dict(equations=True, chemistry=True, working=True),
    "physics": dict(equations=True, working=True),
    "zj_social": dict(materials=True, solution_lines=6),
}


_COMPACT_OVERRIDES = dict(
    body_pt=9.0,
    line_pt=12.0,
    gap_pt=0.8,
    answer_mm=6.5,
    margin_x_mm=11,
    margin_y_mm=8,
    title_pt=12.5,
    section_pt=10.0,
    article_pt=9.0,
    direction_pt=8.2,
    solution_lines=3,
    compact=True,
)


def print_profile(base, *, compact: bool = False, ultra_compact: bool = False):
    profile = {**_COMMON, **_OVERRIDES.get(base, {})}
    if compact or ultra_compact:
        profile.update(_COMPACT_OVERRIDES)
    if ultra_compact:
        profile.update(
            body_pt=8.4,
            line_pt=11.0,
            gap_pt=0.5,
            answer_mm=6.0,
            margin_x_mm=9,
            margin_y_mm=7,
            title_pt=11.5,
            section_pt=9.2,
            article_pt=8.5,
            direction_pt=7.8,
            solution_lines=3,
            ultra_compact=True,
        )
    return profile


ESSAY_COLUMNS = 20
ESSAY_CELL_MM = 8.0
ESSAY_MIN_CELL_MM = 8.0
ESSAY_ROWS = 30
ESSAY_MIN_ROWS = 10


def extract_duration_minutes(text: str) -> int | None:
    """Extract a plain-language exam duration (1..600 min) from title/header/request text."""
    src = str(text or "")
    if not src.strip():
        return None
    kw = r"(?:限时|时长|用时|时间|考试时间|考试时长|建议时间|建议时长|建议用时|作答时间|答题时间|控制在)"
    for pat in (
        rf"{kw}\s*[:：]?\s*(\d{{1,2}})\s*(?:个)?小时\s*(\d{{1,2}})\s*(?:分钟|分)",
        rf"{kw}\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:个)?小时(?!前|后)",
        rf"{kw}\s*[:：]?\s*(\d{{1,3}})\s*(?:分钟|min(?:utes?)?)",
        r"(\d{1,2})\s*(?:个)?小时\s*(\d{1,2})\s*(?:分钟|分)",
        r"(\d{1,3})\s*分钟",
        r"(\d+(?:\.\d+)?)\s*(?:个)?小时(?!前|后)",
    ):
        found: set[int] = set()
        for m in re.finditer(pat, src, re.I):
            if m.lastindex == 2:
                val = int(m.group(1)) * 60 + int(m.group(2))
            elif "小时" in pat:
                val = round(float(m.group(1)) * 60)
            else:
                val = int(m.group(1))
            if 1 <= val <= 600:
                found.add(val)
        if len(found) == 1:
            return next(iter(found))
    return None


def _round_to_5(value: float) -> int:
    return max(5, int(round(value / 5.0) * 5))


def estimate_recommended_minutes(doc: dict) -> tuple[int, int]:
    """Estimate a realistic (min_minutes, max_minutes) exam duration range from PaperDocument."""
    from backend.response_layout import grid_for
    low = 0.0
    high = 0.0
    word_pat = re.compile(r"(\d{1,4})\s*(?:个?单词|词|words?|字)", re.I)
    for sec in doc.get("sections") or []:
        sec_type = str(sec.get("section_type") or "general").strip().lower()
        score_each = sec.get("score_each")
        for grp in sec.get("groups") or []:
            passage = (grp.get("passage_body") or "").strip()
            if passage:
                p_len = len(re.sub(r"\s+", "", passage))
                if sec_type in ("reading", "cloze", "grammar", "word_bank", "task_reading"):
                    read_min = min(6.0, max(1.0, p_len / 280.0))
                    low += read_min * 0.7
                    high += read_min * 1.1
            for q in grp.get("questions") or []:
                pts = q.get("points_value")
                if pts is None:
                    sub_pts = [p.get("points_value") for p in (q.get("subparts") or []) if p.get("points_value") is not None]
                    pts = sum(float(v) for v in sub_pts) if sub_pts else (float(score_each) if score_each is not None else 0.0)
                else:
                    pts = float(pts)
                stem = str(q.get("stem") or "")
                qtype = str(q.get("qtype") or sec_type).strip().lower()
                grid = None if passage or grp.get("media") else grid_for(
                    dict(q, points_value=pts), sec_type, f"{sec.get('title', '')} {sec.get('student_direction', '')}"
                )
                if grid:
                    low += 0.25 if grid.columns > 2 else 1.5
                    high += 0.6 if grid.columns > 2 else 3.0
                elif sec_type == "writing" or qtype == "writing":
                    sizes = [int(v) for v in word_pat.findall(stem)]
                    wc = max(sizes) if sizes else 0
                    if wc >= 400:
                        # e.g. 600字 ≈ 30–35 min, 800字 ≈ 40–45 min
                        base = wc / 20.0
                        low += max(25.0, base)
                        high += max(30.0, base + 5.0)
                    elif wc >= 150:
                        low += 12.0
                        high += 16.0
                    elif wc >= 60:
                        low += 10.0
                        high += 14.0
                    else:
                        low += 8.0
                        high += 12.0
                elif sec_type in ("reading", "short_answer", "solution", "calculation", "task_reading") and not q.get("options"):
                    eff_pts = pts if pts > 0 else 4.0
                    low += max(2.0, eff_pts * 0.95)
                    high += max(3.0, eff_pts * 1.18)
                elif sec_type == "translation":
                    low += max(1.5, pts * 0.6 if pts > 0 else 2.0)
                    high += max(2.5, pts * 0.9 if pts > 0 else 3.0)
                else:
                    # choice, true_false, fill, grammar, cloze, word_bank, reading MCQ
                    low += 0.8
                    high += 1.2
    if high <= 0:
        return (10, 15)
    r_low = _round_to_5(low)
    r_high = max(r_low + 5, _round_to_5(high)) if high - low >= 4 else _round_to_5(high)
    return (r_low, r_high)


def essay_cell_mm(stem, direction, profile, rows=ESSAY_ROWS):
    """Return physical cell width/height in mm for a 20-column Chinese essay grid (hard floor >= 8.0mm)."""
    printable_w = 210.0 - 2.0 * float(profile.get("margin_x_mm", 18))
    max_fit = printable_w / float(ESSAY_COLUMNS)
    if max_fit >= ESSAY_MIN_CELL_MM:
        return ESSAY_CELL_MM
    return ESSAY_MIN_CELL_MM


_CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_EN_NUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}
_NUM_TOKEN = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|[一二两三四五六七八九十\d]{1,2})"


def _parse_count(token):
    token = (token or "").strip()
    if token.isdigit():
        return int(token)
    low = token.lower()
    if low in _EN_NUM:
        return _EN_NUM[low]
    if token in _CN_NUM:
        return _CN_NUM[token]
    if token.startswith("十") and len(token) == 2 and token[1] in _CN_NUM:
        return 10 + _CN_NUM[token[1]]
    return None


_EXPLICIT_GRID_ROW_COL_RE = re.compile(
    r"每行\s*(\d{1,2})\s*格\s*[，,、；;\s]*(?:共|合计|计)?\s*(\d{1,2})\s*行"
)
_EXPLICIT_GRID_COL_ROW_RE = re.compile(
    r"(?:共|合计|计)?\s*(\d{1,2})\s*行\s*[，,、；;\s]*每行\s*(\d{1,2})\s*格"
)
_EXPLICIT_GRID_MULT_RE = re.compile(
    r"(\d{1,2})\s*[×xX*]\s*(\d{1,2})\s*(?:个)?(?:作文)?方?格"
)
_EXPLICIT_GRID_TOTAL_RE = re.compile(
    r"(?:合计|总计|共)\s*(\d{2,4})\s*(?:个)?(?:作文)?方?格"
)


def parse_explicit_essay_grid(text: str) -> tuple[int, int] | None:
    """Return (rows, cols) when text explicitly declares a writing grid specification."""
    s = str(text or "")
    if not s:
        return None
    m = _EXPLICIT_GRID_ROW_COL_RE.search(s)
    if m:
        cols, rows = int(m.group(1)), int(m.group(2))
        if 1 <= cols <= 40 and 1 <= rows <= 60:
            return rows, cols
    m = _EXPLICIT_GRID_COL_ROW_RE.search(s)
    if m:
        rows, cols = int(m.group(1)), int(m.group(2))
        if 1 <= cols <= 40 and 1 <= rows <= 60:
            return rows, cols
    m = _EXPLICIT_GRID_MULT_RE.search(s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if 1 <= a <= 40 and 1 <= b <= 60:
            # Prefer ESSAY_COLUMNS (20) as column count when ambiguous.
            if a == ESSAY_COLUMNS:
                return b, a
            if b == ESSAY_COLUMNS:
                return a, b
            return b, a
    m = _EXPLICIT_GRID_TOTAL_RE.search(s)
    if m:
        total = int(m.group(1))
        if 20 <= total <= 1200:
            return max(1, min(60, ceil(total / ESSAY_COLUMNS))), ESSAY_COLUMNS
    return None


def essay_grid_spec(q, stem, profile, fallback_rows: int = ESSAY_ROWS) -> tuple[int, int]:
    """Single source of truth for essay grid (rows, cols)."""
    section_title = q.get("section_title") or "" if isinstance(q, dict) else ""
    direction = q.get("student_direction") or "" if isinstance(q, dict) else ""
    combined = f"{section_title}\n{direction}\n{stem}"
    explicit = parse_explicit_essay_grid(stem) or parse_explicit_essay_grid(combined)
    if explicit is not None:
        return explicit
    return max(1, min(60, int(fallback_rows or ESSAY_ROWS))), ESSAY_COLUMNS


def _writing_lines(q, stem, profile):
    section_title = q.get("section_title") or ""
    direction = q.get("student_direction") or ""
    combined = f"{section_title}\n{direction}\n{stem}"
    if profile.get("numbered_paragraphs"):
        explicit_grid = parse_explicit_essay_grid(stem) or parse_explicit_essay_grid(combined)
        if explicit_grid is not None:
            exp_rows, _exp_cols = explicit_grid
            return "essay_grid", exp_rows
    word_pat = r"(\d{1,4})\s*(个?单词|词|words?|字)"
    matches = re.findall(word_pat, stem, re.I) or re.findall(word_pat, combined, re.I)
    if matches:
        best_val, best_unit = max(((int(v), u) for v, u in matches), key=lambda pair: pair[0])
        limit = min(1200, best_val)
        is_cjk_chars = "字" in best_unit
        if profile.get("numbered_paragraphs"):
            if limit >= 400:
                return "essay_grid", max(ESSAY_ROWS, ceil((limit + 200) / ESSAY_COLUMNS))
            if limit >= 200:
                return "essay_grid", max(12, ceil((limit + 60) / ESSAY_COLUMNS))
            if limit >= 30:
                return "essay_grid", ESSAY_MIN_ROWS
            return "lines", max(3, min(14, ceil(limit / 30) + 1))
        if is_cjk_chars:
            if limit >= 80:
                return "lines", max(6, min(20, ceil(limit / 25) + 2))
            if limit >= 40:
                return "lines", max(4, min(10, ceil(limit / 25) + 2))
            return "lines", max(3, ceil(limit / 25) + 1)
        if limit >= 80:
            return "lines", max(10, min(16, ceil(limit / 9) + 2))
        if limit >= 40:
            return "lines", max(6, min(10, ceil(limit / 10) + 2))
        return "lines", max(3, ceil(limit / 10) + 1)
    if profile.get("numbered_paragraphs") and re.search(r"微写作|片段写作|小练笔", combined):
        return "lines", 6
    sent_pat = (
        rf"(?:写|仿写|造|写出|编写|造出)\s*({_NUM_TOKEN})\s*(?:个?句子|句|条)"
        rf"|({_NUM_TOKEN})\s*(?:English\s+|complete\s+|short\s+)?sentences?"
    )
    for text in (stem, combined):
        m = re.search(sent_pat, text, re.I)
        if m:
            n = _parse_count(m[1] or m[2])
            if n and 1 <= n <= 15:
                return "lines", max(2, min(10, n + (1 if n <= 5 else 2)))
    if re.search(r"造句|仿写一句|一句话", combined):
        return "lines", 2 if "一句" in combined else 3
    score = q.get("points_value") or 0
    if re.search(r"写一段话|小段|短段|三两句|几句|a\s+(?:short\s+)?paragraph", combined, re.I):
        if 0 < score <= 6:
            return "lines", 5
        if 0 < score <= 10:
            return "lines", 7
        return "lines", 8
    if 0 < score <= 6:
        return "lines", max(3, min(6, ceil(score)))
    if 0 < score <= 10:
        return "lines", 8
    return "lines", profile["writing_lines"]


_TF_PAIRS = (
    frozenset({"正确", "错误"}),
    frozenset({"对", "错"}),
    frozenset({"true", "false"}),
    frozenset({"t", "f"}),
    frozenset({"√", "×"}),
    frozenset({"✓", "✗"}),
    frozenset({"是", "否"}),
)
_TRAILING_EMPTY_PAREN_RE = re.compile(r"[\s\u3000]*[（(][\s\u3000]*[）)][\s\u3000]*$")


def _norm_tf_token(text: str) -> str:
    return re.sub(r"[\s.。!！、，,；;()（）]+", "", str(text or "")).lower()


def is_binary_tf_options(options) -> bool:
    """Detect redundant binary true/false option pairs such as 正确/错误, 对/错, T/F."""
    if not isinstance(options, list) or len(options) != 2:
        return False
    texts = [o.get("text", "") if isinstance(o, dict) else str(o) for o in options]
    pair = frozenset(_norm_tf_token(t) for t in texts)
    return pair in _TF_PAIRS


def map_tf_answer_from_options(answer: str, options) -> str:
    """If an answer refers to A/B of stripped binary TF options, map it to the option text."""
    ans = str(answer or "").strip()
    upper = ans.upper()
    if upper in ("A", "B") and is_binary_tf_options(options):
        idx = 0 if upper == "A" else 1
        opt = options[idx]
        text = opt.get("text", "") if isinstance(opt, dict) else str(opt)
        return str(text).strip() or ans
    return ans


def normalize_true_false_stem(stem: str) -> str:
    """Ensure a true/false question stem ends with a single clean blank （　　）."""
    text = str(stem or "").rstrip()
    if not text:
        return "（\u3000\u3000）"
    text = _TRAILING_EMPTY_PAREN_RE.sub("", text).rstrip()
    return text + "（\u3000\u3000）"


def is_true_false_question(q: dict, section_type: str = "") -> bool:
    return (
        section_type == "true_false"
        or q.get("qtype") == "true_false"
        or is_binary_tf_options(q.get("options") or [])
    )


_INLINE_BLANK_RE = re.compile(r"_{2,}|＿{2,}")
_BOILERPLATE_NOTE_RE = re.compile(
    r"(?:[（(]\s*)?"
    r"(?:"
    r"(?:本题|本小题|此题)(?:共|满)?\s*\d+(?:\.\d+)?\s*分[^。；;\n）)]*"
    r"|(?:计算|结果|解答)(?:过程)?(?:需|须|应|要)?带单位"
    r"|开放分析(?:需|须|应)?写出依据"
    r"|(?:选填|填写|填)\s*[“\"][^”\"]+[”\"](?:[^）)\n。；;]{0,30})"
    r"|(?:提示|注|注意|不计|忽略|保留)\s*[:：]?[^）)\n。；;]{0,40}"
    r")"
    r"[。；;]?(?:\s*[）)])?"
)
_OPEN_DEMAND_RE = re.compile(
    r"(?:简述|说明|分析|论述|证明|推导|计算|求(?:出|解|值|证)?|回答|谈谈|概括|解释|为什么|怎么|如何|理由|依据|建议|措施|步骤|过程|画出|作图|[？?])"
)
_TAIL_OPEN_DEMAND_RE = re.compile(
    r"(?:[？?]|为什么|(?:并|请|试)\s*(?:说明|分析|解释|简述|写出|计算|证明|推导|举一?例)|说明理由|解释原因|举一?例)"
)
_CALC_WORKING_RE = re.compile(
    r"(?:计算|求(?:出|解|值|证|得)?|证明|推导|解方程|列式|多大|多少|是多少|为几|需要多少|至少需要|最多能)"
)


def _strip_meta_notes(text: str) -> str:
    """Remove trailing score/unit boilerplate and parenthetical fill hints before task classification."""
    return _BOILERPLATE_NOTE_RE.sub("", str(text or "")).strip()


def is_inline_blank_only_text(text: str) -> bool:
    """Return True iff text contains inline blanks and no separate open-ended demand without a blank."""
    raw = str(text or "").strip()
    if not raw or not _INLINE_BLANK_RE.search(raw):
        return False
    s = _strip_meta_notes(raw)
    if not s or not _INLINE_BLANK_RE.search(s):
        return True
    # Split into sentence-like clauses; keep a '?' attached when immediately followed by an inline blank.
    segments = re.split(r"[。；;！!\n]+|[？?](?!\s*(?:_{2,}|＿{2,}))", s)
    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        if _INLINE_BLANK_RE.search(seg):
            # Check if a separate open question/action trails after the final blank in the same sentence.
            matches = list(_INLINE_BLANK_RE.finditer(seg))
            tail = seg[matches[-1].end():].strip()
            if tail and _TAIL_OPEN_DEMAND_RE.search(tail):
                return False
            continue
        # A sentence without any blank that asks an open-ended question/calculation means it is NOT inline-blank-only.
        if _OPEN_DEMAND_RE.search(seg):
            return False
    return True


def _single_reaction(q, profile):
    """A single symbolic response needs writing room, even in a calculation section."""
    stem = q.get("stem") or ""
    payload = q.get("payload") or {}
    return (profile.get("chemistry") and not (q.get("options") or payload.get("subparts") or payload.get("work_lines"))
            and (q.get("points_value") or 0) <= 3 and len(stem) <= 55
            and re.fullmatch(r"(?:请)?(?:写出|书写|写下|配平)[^，,；;。？\n]{0,36}化学方程式[。．：:]?", stem)
            and not re.search(r"计算|解释|说明|分别|各|两|[二三四五六\d]个|过程|步骤|并|推导", stem))


def needs_working_prefix(q: dict, kind: str, profile: dict, *, parts: list | None = None, part_text: str | None = None) -> bool:
    """Only emit '解：' working blocks for math/physics calculation/proof solutions, never pure fills or non-calc prompts."""
    if not profile.get("working"):
        return False
    if not parts and part_text is None and _single_reaction(q, profile):
        return False
    if kind not in ("solution", "calculation"):
        return False
    section_title = str(q.get("section_title") or "")
    if any(k in section_title for k in ("实验", "探究", "简答", "填空", "阅读", "材料")):
        return False
    if q.get("options") or re.search(r"看图列式|口算|竖式|脱式|配平|直接写(?:出)?得数", section_title):
        return False
    if (not parts and part_text is None
            and re.match(r"^(?:化简|因式分解|配平|竖式|脱式)[：:]", (q.get("stem") or "").strip())
            and not re.search("证明|求证|解释|推导|讨论|说明理由", q["stem"])):
        return False
    if profile.get("chemistry") or not re.search("解答|证明|应用|实际问题", section_title):
        # Integrated science / chemistry: only use '解：' when the prompt/part genuinely involves calculation/proof.
        if "计算" in section_title:
            return True
        if part_text is not None:
            return bool(_CALC_WORKING_RE.search(_strip_meta_notes(part_text)))
        if parts is not None:
            combined = " ".join(_strip_meta_notes(p.get("text") or "") for p in parts)
        else:
            payload = q.get("payload") or {}
            combined = f"{_strip_meta_notes(q.get('stem') or '')} " + " ".join(
                _strip_meta_notes(p.get("text") or "") for p in (payload.get("subparts") or [])
            )
        return bool(_CALC_WORKING_RE.search(combined))
    return True


def answer_area(q, kind, profile):
    """Resolve (kind, rows) once, before the native document and its PDF projection."""
    payload = q.get("payload") or {}
    area = q.get("answer_area", payload.get("answer_area"))
    stem = q.get("stem") or ""
    style = area.get("kind") if isinstance(area, dict) else area
    if style in ("none", "lines", "working", "essay_grid"):
        default = ESSAY_ROWS if style == "essay_grid" else 3
        count = area.get("lines", area.get("rows")) if isinstance(area, dict) else None
        if style == "none":
            return "none", 0
        return style, min(60, count) if type(count) is int and count > 0 else default
    if kind == "writing":
        return _writing_lines(q, stem, profile)
    if kind in ("solution", "calculation", "short_answer") and _single_reaction(q, profile):
        return "lines", 2
    options = q.get("options") or []
    is_tf = is_true_false_question(q, kind)
    section_title = q.get("section_title") or ""
    if not options and not is_tf and re.search(r"病句|修改下列?病句|修改病句", f"{section_title}\n{stem}"):
        return "lines", 2
    if kind == "task_reading" and "____" in stem and not re.search(r"回答|简述|写出|说明|解释", stem):
        ans = "".join(str(a).strip() for a in (q.get("answers") or []))
        if not ans or (len(ans) == 1 and ans.upper() in "ABCDE"):
            return "none", 0
    if kind in {"general", "solution", "calculation", "short_answer"} and not options:
        if "看图列式" in section_title + stem and not payload.get("subparts"):
            return "lines", 2
        # Short arithmetic with an answer sentence needs room for the expression and reply.
        if (profile.get("working") and not payload.get("work_lines")
                and re.search("答语|写出算式", stem + (q.get("student_direction") or ""))
                and not re.search("证明|求证|推导|讨论|方程|函数", stem)
                and len(stem) <= 125):
            count = len(payload.get("subparts") or [])
            return "lines", max(3, 2 * count, min(5, ceil((q.get("points_value") or 0) / 2)))
    if kind in ("short_answer", "task_reading", "solution", "calculation"):
        parts = payload.get("subparts") or []
        if parts:
            open_parts = [p for p in parts if not is_inline_blank_only_text(p.get("text") or "")]
            if not open_parts:
                return "none", 0
        else:
            if is_inline_blank_only_text(stem):
                return "none", 0
            open_parts = []
        working = needs_working_prefix(q, kind, profile, parts=open_parts if parts else None)
        if parts:
            open_score = sum(p.get("points") or 0 for p in open_parts)
            if not open_score and q.get("points_value"):
                open_score = ceil((q.get("points_value") or 0) * len(open_parts) / max(1, len(parts)))
            score = open_score
            actions = "".join(p.get("text", "") for p in open_parts)
            open_count = len(open_parts)
        else:
            score = q.get("points_value") or 0
            actions = stem
            open_count = 0
        is_mixed_parts = bool(parts and len(open_parts) < len(parts))
        extra = (
            (1 if (is_mixed_parts and score <= 4) else 2)
            if re.search("分析|论述|证明|推导|说明理由|解释原因", actions)
            else 0
        )
        if profile.get("compact"):
            min_rows = 4 if score >= 8 else 3
            compact_rows = max(min_rows, min(5, open_count + 1)) if open_count else min_rows
            return ("working" if working else "lines"), compact_rows
        if is_mixed_parts:
            # Ensure every open subpart gets comfortable writing height (>=3 lines, or >=4 for working)
            # without inflating a single low-point experiment analysis subpart into 5 excessive lines.
            per_open_min = 4 if (working and open_count == 1) else 3
            base_rows = open_count * per_open_min
            if working and open_count >= 2:
                base_rows += 1
            computed_rows = max(
                base_rows,
                min(30, ceil(score * 0.8) + extra),
                (payload.get("work_lines") or 0) if working else 0,
            )
            if not working and open_count == 1 and score <= 3:
                computed_rows = min(computed_rows, 3)
            return ("working" if working else "lines"), computed_rows
        base_rows = profile["solution_lines"]
        return ("working" if working else "lines"), max(
            base_rows,
            open_count * 2,
            4 if working else 0,
            min(30, ceil(score * 0.8) + extra),
            (payload.get("work_lines") or 0) if working else 0,
        )
    if kind == "reading" and not options and not is_tf:
        parts = payload.get("subparts") or []
        score = q.get("points_value") or sum(p.get("points") or 0 for p in parts)
        actions = stem + "".join(p.get("text", "") for p in parts)
        has_blank_only = bool(re.search(r"_{2,}|＿{2,}", stem)) and not re.search(
            r"简述|说明|分析|概括|回答|写出|翻译|谈谈|解释|原因|理由|作用|含义|启示|赏析|[？?]",
            actions,
        )
        if not has_blank_only:
            if profile.get("compact"):
                min_rows = 4 if score >= 8 else 3
                return "lines", (max(min_rows, min(5, len(parts) + 1)) if parts else min_rows)
            by_score = ceil(score * 0.7) if score > 0 else 3
            if len(parts) >= 2 and score >= 12 and q.get("subject_id") in {"history", "social", "zj_social"}:
                return "lines", min(12, ceil(score * 2 / 3))
            rows = max(3, min(8, max(by_score, len(parts) * 2))) if parts else max(3, min(6, by_score))
            return "lines", rows
    if kind == "translation" and not options and not is_tf and not (q.get("passage_body") and not stem.strip()):
        score = q.get("points_value") or 0
        return "lines", max(2, min(4, ceil(score * 0.7) if score > 0 else 2))
    if kind == "general":
        if not options and not is_tf:
            parts = payload.get("subparts") or []
            score = q.get("points_value") or sum(p.get("points") or 0 for p in parts)
            actions = stem + "".join(p.get("text", "") for p in parts)
            has_blank = bool(re.search(r"_{2,}|＿{2,}", stem))
            is_open_prompt = bool(
                parts
                or re.search(
                    r"简述|说明|分析|列举|比较|谈谈|写出|回答|概括|原因|理由|影响|意义|作用|启示|措施|建议|观点|如何|为什么|怎么|材料|探究|论述|[？?]",
                    actions,
                )
            )
            if not has_blank and (score >= 3 or is_open_prompt):
                if profile.get("compact"):
                    min_rows = 4 if score >= 8 else 3
                    return "lines", (max(min_rows, min(5, len(parts) + 1)) if parts else min_rows)
                by_score = ceil(score * 0.8) if score > 0 else 3
                rows = max(3, min(6, max(by_score, len(parts) * 2))) if parts else max(3, min(5, by_score))
                return "lines", rows
    if kind in ("choice", "fill", "reading", "true_false"):
        task = stem + "".join(p.get("text", "") for p in payload.get("subparts") or [])
        if re.search(r"(?:说明|简述|写出|解释|给出)(?:其|你的|判断的|计算|解题|推理|解答|主要|相关|的)*(?:原因|理由|过程|依据|步骤)", task):
            return "lines", 3
    return "none", 0


def part_lines(parts, lines):
    if not parts:
        return []
    open_indices = [i for i, p in enumerate(parts) if not is_inline_blank_only_text(p.get("text") or "")]
    counts = [0] * len(parts)
    if not open_indices or lines <= 0:
        return counts
    weights = [
        (parts[i].get("points") or 1) * (1.5 if re.search("分析|论述|证明|解释", parts[i].get("text") or "") else 1)
        for i in open_indices
    ]
    # Reserve space for every response before distributing by relative weight.
    floor = min(2, lines // len(open_indices))
    for i in open_indices:
        counts[i] = floor
    for _ in range(lines - sum(counts)):
        pos = max(range(len(open_indices)), key=lambda k: (counts[open_indices[k]] == 0, weights[k] / (1 + counts[open_indices[k]])))
        counts[open_indices[pos]] += 1
    return counts


def section_break(kind, first, profile, previous):
    area, lines = answer_area(first, kind, profile)
    return previous and ((area == "essay_grid" and lines >= 20) or
                         (kind == "writing" and area == "lines" and lines >= 10))


def print_instruction(base, kind):
    rules = []
    if kind in {"choice", "reading"}:
        rules.append("给足条件与设问，不拆到 parts。题干不直接给答案。单选确认唯一最佳项，多选列全。每个选项独立，不用“以上皆是”等依赖顺序的选项。解析按内容说明理由，不引用选项字母。")
    if kind == "reading":
        rules.append("阅读理解设问中的前提、引用原话和人物动作须能在原文中准确定位，严禁编造原文不存在的“反复出现/多次提到”；“找出相关句子”类题目须说明唯一指向或教师卷容纳全部合理位置；开放题采分点兼顾正反合理表态。")
    if base == "english" and kind == "choice":
        rules.append("完整读回填好答案的句子，核对动词与修饰语、词性和比较范围。每题一空，排除同样成立的口语变体。")
    if base == "english" and kind in {"grammar", "cloze", "writing"}:
        rules.append("按已学范围命题。语法括号给词按需可多词，无提示一般一词，教师指定优先。完形代回上下文说明最优依据。")
    if kind == "fill":
        rules.append("每个作答位置用 ____ 标记，不用空格或答案代替空位。")
    if kind == "writing":
        rules.append("题面明写字数范围、情境、具体任务与所有评分硬要求（如要点个数、开头结尾要求），杜绝隐藏评分标准。范文和采分点只放在教师答案中。")
    if base == "chinese" and kind == "short_answer":
        rules.append("同篇文本只在本组 passage 给一次，按自然段或诗行换行，不预编段号；题干只写设问。同音字/形近字辨析题请提供备选字或拼音，避免无提示多解。病句修改每句必须含真实可改语病，严禁出现“无语病/无需修改”。")
    if base == "zj_social" and kind == "short_answer":
        rules.append("材料一、材料二各起一段放在 stem，给具体事实和必要年份；非官方核实统计数据必须显式标明“（模拟数据）”；历史史实与制度表述严谨准确。小问放在 parts，不在 stem 重复。"
                     "参考答案按小问列出关键词、证据及采分点，各点换行。")
    if base in {"physics", "chemistry", "zj_science"}:
        rules.append(r"量符号用数学斜体，单位、化学式元素用 \mathrm 正体，数字下标规范。计算题给足常数、方向、初始状态和单位，确保条件齐全、答案唯一。连接体题明确轻绳只能承受拉力不能推物块，受拉力的物块必须在牵引方向前方。实验写清预处理、控制变量、点数/段数一致与观测条件，结论不能超出证据。")
    if base == "math":
        rules.append(r"分式写 \frac{分子}{分母}，根式写 \sqrt{}，方程组用 cases，变量与标准函数分开。注意标明定义域与取值范围，先确认构型可行，按题意列全所有解。主观大题教师卷须提供分步/小问采分点拆分。")
    return "\n".join(rules)


_LETTERS = "ABCD"
_DEPENDENT = re.compile(r"以上(选项|说法)?(均|都|全)|上述(选项)?(均|都|全)|[A-D]、[A-D](两项|都|均)|"
                        r"(?:all|none) of (?:the )?above|both [A-D] and [A-D]", re.I)
_MATH_SPAN_RE = re.compile(r"(\$\$[^\n$]+\$\$|\$[^\n$]+\$)")
_ENTITY_PREFIX_GUARD = r"(?<![A-Za-z0-9.点角边线面圆弧段体物块球杯管瓶液气灯表关极板])"
_ENTITY_SUFFIX_GUARD = r"(?!\s*(?:市|国|地|省|校|卷|级|类|组|股))"
_NON_OPTION_ENTITY_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:物体|物块|小?球|杯|管|瓶|液|气|灯|表|关|极板|点|角|边|线|面|圆|弧|段|体)\s*[A-D]"
    r"|[A-D]\s*(?:市|国|地|省|校|卷|级|类|组|股))(?![A-Za-z0-9])"
    r"|\b(?:Vitamin|Grade|Type|Class|Group|Section|Part|Model|Level|Plan)\s+[A-D]\b"
)
_STANDALONE_OPT_LETTER_RE = re.compile(r"(?<![A-Za-z0-9])[A-D](?![A-Za-z0-9])")
_OPT_REF_RE = re.compile(
    r"(?P<prefix>(?:选项|故选|应选|所以选|因此选|本题选|故答案[是为]|正确答案[是为]|答案[是为]|正确选项[是为]|排除|选择)\s*)"
    r"(?P<klist>[A-D](?:\s*[、,，和与及]\s*[A-D])*)(?![A-Za-z0-9])"
    r"|" + _ENTITY_PREFIX_GUARD +
    r"(?P<clist>[A-D](?:\s*[、,，和与及]\s*[A-D]){1,3})"
    r"(?=\s*(?:项|选项|两项|三项|四项|均|都|全|是|为|属|错|对|正|不|符|违|无|有|中|的|指|描|表|说|可|能|未|仅|只|[“\"‘'(（，,。；;：:]|[\u4e00-\u9fff]|$))"
    r"|" + _ENTITY_PREFIX_GUARD +
    r"(?P<single>[A-D])" + _ENTITY_SUFFIX_GUARD +
    r"(?![、,，和与及]\s*[A-D](?![A-Za-z0-9]))"
    r"(?=\s*(?:项|选项|正确|错误|不符|符合|不对|错[误，。；]|对[，。；]|最?(?:贴切|恰当|合适|合理)|[“\"‘'(（]|"
    r"(?:中|为|是|属|能|不|指|描|表|说|可|无|有|违|未|仅|只|应|将|的|所|以|程|否|脱|立)[\u4e00-\u9fff])"
    r"|[.．：:]\s*\S)"
    r"|(?:^|(?<=[；;，,。、]))\s*" + _ENTITY_PREFIX_GUARD +
    r"(?P<clause_single>[A-D])" + _ENTITY_SUFFIX_GUARD +
    r"(?![、,，和与及]\s*[A-D](?![A-Za-z0-9]))"
    r"(?=\s*(?:[“\"‘'(（]|[\u4e00-\u9fff]{2,}))"
)


def _has_unmatched_option_letter(explanation: str) -> bool:
    """Return True if explanation still contains a standalone [A-D] not recognized as an option ref or entity."""
    if not explanation:
        return False
    cleaned = _MATH_SPAN_RE.sub(" ", explanation)
    cleaned = _NON_OPTION_ENTITY_RE.sub(" ", cleaned)
    cleaned = _OPT_REF_RE.sub(" ", cleaned)
    return bool(_STANDALONE_OPT_LETTER_RE.search(cleaned))


def _remap_explanation_letters(explanation: str, mapping: dict[str, str]) -> str:
    """Remap choice option letters in explanation text while preserving math spans and physical symbols."""
    if not explanation:
        return ""

    def _sub_letters(chunk: str) -> str:
        return re.sub(r"[A-D]", lambda m: mapping[m.group(0)], chunk)

    def _replace(match: re.Match) -> str:
        if match.group("klist") is not None:
            return (match.group("prefix") or "") + _sub_letters(match.group("klist"))
        if match.group("clist") is not None:
            return _sub_letters(match.group("clist"))
        if match.group("single") is not None:
            return mapping[match.group("single")]
        full = match.group(0)
        letter = match.group("clause_single")
        pos = full.rfind(letter)
        return full[:pos] + mapping[letter] + full[pos + 1:]

    parts = _MATH_SPAN_RE.split(explanation)
    for idx in range(0, len(parts), 2):
        parts[idx] = _OPT_REF_RE.sub(_replace, parts[idx])
    return "".join(parts)


def stated_key(explanation):
    """Only an explicit choice conclusion, never a letter in a formula or an incidental reference."""
    keys = {next(g for g in m if g) for m in re.findall(
        r"(?:^|[，。；：,;！\n]\s*)(?:故选|因此选|所以选|本题选|正确答案[是为]|答案[是为])"
        r"\s*([A-E])(?=\s*(?:[。；，.,;！]|$))"
        r"|(?:^|[，。；：,;！\n]\s*)选项\s*([A-E])\s*是正确(?:的|答案|选项|的答案|的选项)(?=[。；，.,;！]|$)"
        r"|(?:^|[，。；：,;！\n]\s*)([A-D])\s*项最?(?:贴切|恰当|符合|合适|合理|正确)(?=[，。；.,;！]|$)"
        r"|(?:^|[，。；：,;！\n]\s*)([A-D])\s*(?:项)?正确(?=[，。；;]|$)",
        explanation or "")}
    return keys.pop() if len(keys) == 1 else None


def balance_choices(rows, existing=()):
    """Permute new, independent four-way questions once, before any snapshot or bank write."""
    counts = Counter(q["answers"][0] for q in existing if len(q.get("answers", [])) == 1 and len(q.get("options", [])) == 4)
    for q in rows:
        options, answers = q["options"], q["answers"]
        if len(options) != 4 or not all(options) or len(answers) != 1 or answers[0] not in tuple(_LETTERS):
            continue
        answer = answers[0]
        if any(_DEPENDENT.search(o) for o in options):
            counts[answer] += 1
            continue
        orig_expl = q.get("explanation") or ""
        # Fail-closed guard: skip shuffling if any standalone [A-D] is not safely matched.
        if _has_unmatched_option_letter(orig_expl):
            counts[answer] += 1
            continue
        rng = Random((q.get("stem") or "") + "\n".join(options))
        least = min(counts[c] for c in _LETTERS)
        candidates = [c for c in _LETTERS if counts[c] == least]
        target = rng.choice(candidates) if sum(counts.values()) else answer
        if target == answer:
            counts[target] += 1
            continue
        order = list(_LETTERS)
        order.remove(answer)
        rng.shuffle(order)
        order.insert(_LETTERS.index(target), answer)
        mapping = dict(zip(order, _LETTERS))
        new_expl = _remap_explanation_letters(orig_expl, mapping)
        # Guard: if original explanation had a consistent stated_key and remapping broke it, skip shuffling.
        if stated_key(orig_expl) == answer and stated_key(new_expl) != target:
            counts[answer] += 1
            continue
        counts[target] += 1
        q.update(options=[options[_LETTERS.index(c)] for c in order], answers=[target])
        q["explanation"] = new_expl
