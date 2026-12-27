"""Small, auditable cross-checks on the actual student evidence and teacher key.

Nothing here rewrites a paper or treats missing evidence as a proved error.
The same checks run on import, saved papers, previews and repair candidates.
"""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from itertools import combinations
import re

from backend.docx_helpers import _stem_blocks
from backend.print_rules import parse_explicit_essay_grid
from backend.math_verify import equation_answer_error, normalize_math

_SCIENCE = {"chemistry", "physics", "science", "zj_science", "biology"}
_GROUP = re.compile(r"^(?:实验|试验)?(?:组别|组号|编号|序号|组|次数|代号)$|^(?:实验|试验)$")
_RESULT = re.compile(r"现象|结果|读数|所需时间|耗时|用时|测得|变化量|产量|生成量|速率|记录值|观察值")
_MISSING = {"", "—", "-", "/", "?", "？", "未测", "未知", "略"}


def _value(cell):
    cell = re.sub(r"\s+", "", str(cell)).strip("$")
    if re.fullmatch(r"[+-]?\d{1,12}(?:\.\d{1,12})?", cell):
        return Decimal(cell)
    return cell


def _tables(group, q):
    for source, key in ((group, "passage_body"), (q, "stem")):
        for block in _stem_blocks(source.get(key) or ""):
            if not isinstance(block, str):
                yield block
        for media in source.get("media") or []:
            rows = media.get("rows") if media.get("type") == "table" else None
            if rows:
                yield rows[0], rows[1:]


def _name(text):
    return re.sub(r"质量|体积|用量|剂量", "用量", re.split(r"[/（(]", re.sub(r"\s+", "", text))[0])


def _comparison(group, q, direction):
    """Enumerate equal-control pairs for a uniquely identifiable table and variable."""
    stem = re.sub(r"\s+", "", q.get("stem") or "")
    target = re.search(r"(?:探究|研究|检验|比较)(?:改变|不同)?([^，。；？]{1,22}?)对[^，。；？]+?的影响", stem)
    if not target or not re.search(r"选择|应选|哪两|哪几|哪组", stem):
        return
    context = direction + (group.get("passage_body") or "").split("|")[0] + stem
    if re.search(r"仅限|限定|非零|大于零|大于0|不为0|不为零|均加入|均添加|都加入|均含|不考虑|排除|指定|固定在|组中选|在第?\d+组|以.{1,6}为对照", context):
        return
    tables = list(_tables(group, q))
    if len(tables) != 1:
        return
    header, data = tables[0]
    if not 3 <= len(header) <= 12 or not 2 <= len(data) <= 30:
        return
    names = [_name(h) for h in header]
    ids = [i for i, h in enumerate(names) if _GROUP.fullmatch(h)]
    results = [i for i, h in enumerate(names) if _RESULT.search(h)]
    var = _name(target[1].removesuffix("变化"))
    targets = [i for i, h in enumerate(names) if var and (h == var or h.endswith(var))]
    if len(ids) != 1 or len(results) != 1 or len(targets) != 1:
        return
    key, outcome, factor = ids[0], results[0], targets[0]
    if len({key, outcome, factor}) != 3:
        return
    rows = {}
    for row in data:
        if len(row) != len(header):
            return
        label = re.sub(r"^(?:实验|第)|组$", "", str(row[key]).strip())
        vals = tuple(map(_value, row))
        if not re.fullmatch(r"\d{1,3}|[A-Z]|[甲乙丙丁戊己庚辛壬癸]", label) or label in rows or any(v in _MISSING for v in vals):
            return
        rows[label] = vals
    controls = set(range(len(names))) - {key, outcome, factor}
    pairs = [(a, b) for a, b in combinations(rows, 2)
             if rows[a][factor] != rows[b][factor] and all(rows[a][i] == rows[b][i] for i in controls)]
    answers = q.get("answers") or []
    if len(answers) < 2 or not all(a.strip() in rows for a in answers[:2]):
        return
    chosen = tuple(a.strip() for a in answers[:2])
    if chosen not in pairs and chosen[::-1] not in pairs:
        changed = [names[i] for i in sorted(controls) if rows[chosen[0]][i] != rows[chosen[1]][i]]
        reason = "还改变了" + "、".join(changed) if changed else "目标变量未变化"
        return "control_pair_conflict", "answers", f"所选两组{reason}，请复核能否单独比较{target[1]}。"
    if len(pairs) <= 1:
        return
    rubric = "；".join(q.get("rubric") or [])
    # "任写一个控制量" must not exempt an unrelated fixed pair of group labels.
    selection = [clause for clause in re.split("[；。]", rubric)
                 if re.search("配对|组合|对照|实验|组别|组号|两组|一组|选组|成对", clause)]
    if any(re.search(r"任(?:意|选|写|答|举|取|一)|均可|都可|等价|也可|亦可|仅比较|只比较", s)
           for s in selection):
        return
    if not re.search(r"(?:选|实验|组)[^；。]{0,12}得\s*\d|仅限|唯一", rubric):
        return
    candidates = "、".join(f"{a}与{b}" for a, b in pairs[:6])
    zero = "含零值组，请区分有无和不同用量。" if any(rows[i][factor] == 0 for pair in pairs for i in pair) else ""
    return "control_pair_scope", "rubric", (
        f"按表中条件，仅{target[1]}不同的组合有{candidates}{'等' if len(pairs)>6 else ''}。{zero}"
        "请核对是否允许其他组合，按成对证据给分，或在题干写明限制。"
    )


_PERIOD = re.compile(r"(?<!\d)(\d{3,4})年?\s*(?:—+|至|到|[-~～–])\s*(\d{3,4})年")
_DATE = re.compile(r"(?<!\d)(?:(\d{3,4})年|(\d{1,2})世纪(\d0)(?:[—～至-](\d0))?年代)")


def _period_gap(stem, answer):
    bounds = _PERIOD.search(stem)
    if not bounds or not re.search("阶段|分期|演变|历程|变迁", stem) or re.search("任选|举例|任举|其中|公元前", stem):
        return
    start, end = map(int, bounds.groups())
    if not 10 <= end - start <= 500:
        return
    # Only an explicit chronological opening is useful evidence. A first date
    # buried in prose need not be the beginning of the student's account.
    text = re.sub(r"^\s*(?:[（(]\d+[）)])?\s*(?:[^，。；\d]{0,12}[：:])?\s*", "", answer)
    first = _DATE.match(text)
    if not first:
        return
    year = int(first[1]) if first[1] else (int(first[2])-1)*100 + int(first[3])
    if start + 10 <= year <= end and str(start) not in answer:
        return f"设问从{start}年起，参考答案首段从{first[0]}写起。请核对起始阶段是否有依据和采分点，或收窄设问时段。"


def _number(text):
    text = normalize_math(text)
    text = re.sub(r"^\(([+-]?\d+)\)/\((\d+)\)$", r"\1/\2", text)
    if re.fullmatch(r"[+-]?\d{1,9}(?:\.\d{1,6}|/[1-9]\d{0,8})?", text):
        return Fraction(text)


def _choice_reason(q):
    answers = q.get("answers") or []
    if not re.search(r"漏(?:掉)?[乘除]", q.get("explanation") or ""):
        return
    options = {o["key"]: _number(o["text"]) for o in q.get("options") or [] if len(o["text"]) <= 48}
    if len(answers) != 1 or options.get(answers[0]) is None:
        return
    for m in re.finditer(r"([A-H])\s*项?\s*漏(?:掉)?([乘除])(?:以)?\s*(\$[^$]{1,24}\$|\d+(?:/\d+|\.\d+)?)(?=[，。；、,;.\s]|$)", q.get("explanation") or ""):
        factor = _number(m[3])
        if not factor or options.get(m[1]) is None:
            continue
        correct = options[answers[0]]
        wrong = correct / factor if m[2] == "乘" else correct * factor
        if options[m[1]] != wrong:
            keys = "、".join(k for k, v in options.items() if v == wrong)
            match = f"，对应{keys}项" if keys else ""
            return f"由答案数值{correct}反算，漏{m[2]}{factor}得到{wrong}{match}，与解析所指的{m[1]}项不符。请核对错因。"


def review_evidence(subject, group, q, direction):
    """Yield code, affected field and evidence, never a new answer key."""
    stem = q.get("stem") or ""
    if q.get("options"):
        if subject == "math" and (message := _choice_reason(q)):
            yield "choice_reason_mismatch", "explanation", message
        return
    if subject == "chinese" and q.get("qtype") == "writing" and q.get("answer_lines") is None:
        task = direction + "\n" + stem
        grid = parse_explicit_essay_grid(stem) or parse_explicit_essay_grid(task)
        targets = re.findall(r"(?<!\d)(\d{2,4})\s*字(?!词|形|符|以内|以下)", task)
        if (grid and len(targets) == 1 and not re.search(r"不超过|至多|最多|限写|上限|不多于", task)):
            rows, cols = grid
            target = int(targets[0])
            if rows * cols <= target:
                yield "essay_grid_capacity", "stem", (
                    f"写作目标为{target}字，指定{rows}行×{cols}格共{rows*cols}格。"
                    "标题、分段和标点也可能占格，建议多留几行。已保留指定规格。"
                )
    # Reuse the exact polynomial verifier on the import/save/repair path too.
    # Do not compare a restricted domain, a single requested root or an applied
    # problem against the unrestricted real solution set.
    if (subject == "math" and not q.get("subparts") and not group.get("passage_body")
            and not (group.get("media") or q.get("media"))
            and len(stem) <= 100 and not re.search(r"正根|负根|整数|范围|限制|一个解|其中|大于|小于|取值|复数|虚数|[<>≤≥]", direction)
            and re.fullmatch(r"\s*(?:请)?解(?:一元[一二]次)?方程\s*[：:]?\s*[$\da-z+\-−=^²{}()（）.×* \t]+\s*[。.]?", stem)
            and stem.count("=") == 1 and stem.count("^") + stem.count("²") <= 3
            and not re.search(r"\^\s*[-({]|\*\*|\d{10}|\^\s*\d\s*\^", stem)
            and q.get("answers") and len(q["answers"]) <= 4
            and all(len(a) < 60 and not re.search(r"[*^²³⁴⁵⁶⁷⁸⁹]", a) for a in q["answers"])):
        try:
            reason = equation_answer_error(stem.rstrip("。."), q["answers"])
        except (ImportError, ValueError, ArithmeticError, RuntimeError):
            reason = None
        if reason:
            yield "equation_solution_set", "answers", reason + "，请逐根代回并检查漏解或增根。"
    if subject in _SCIENCE:
        if result := _comparison(group, q, direction):
            yield result
        rubric = "；".join(q.get("rubric") or [])
        if (re.search(r"是否(?:同意|赞同|认同|支持)|你同意吗", stem) and re.search(r"数据|证据|表中|实验", stem)
                and re.search(r"答[“「]?不?(?:同意|赞同|认同|支持)[”」]?\s*得\s*\d", rubric)
                and not re.search(r"有条件|限定|均可|合理.*给分|证据充分|亦可|也可", rubric)):
            yield "claim_evidence_scope", "rubric", "评分给立场单独赋分。请区分实测点、区间趋势和普遍结论，明确限定条件的表述如何按数据与推理给分。"
    if subject in {"history", "social", "zj_social"}:
        parts = q.get("subparts") or []
        answers = q.get("answers") or []
        for i, part in enumerate(parts or [q]):
            values = part.get("answers") or ([answers[i]] if len(answers) == len(parts) else [])
            if values and (msg := _period_gap(part.get("stem") or "", values[0])):
                prefix = f"第（{i+1}）问" if parts else ""
                yield "period_coverage", "answers", prefix + msg
