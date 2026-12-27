"""Response shapes depend on the task and its contents, never the grade."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Grid:
    columns: int
    height_mm: int


_DIRECT = re.compile(r"口算|速算|直接写(?:出)?(?:得数|结果|答案)|听写|默写词语|词形转换|词形变化|单词变形|看拼音写词语|dictation|word forms?", re.I)
_PROCESS = re.compile(r"竖式|脱式|解(?:下列)?(?:一元[一二]次)?方程|解不等式|化简|因式分解|配平|简便计算|简算|列式验算")
_COMPLEX = re.compile(r"证明|求证|说明理由|解释|推导|讨论|探究|作图|画出|应用题|解答题|实际问题|写出答语|为什么|[?？]")
_EXPRESSION = re.compile(r"^[※★*]?[0-9a-zA-Zπ√²³^{}()[\]（）.·÷×+\-−*/%＝=_＿:：<>≤≥]+$")


def grid_for(q: dict, kind: str, context: str) -> Grid | None:
    """Only small self-contained prompts fit a row. Never split a material group."""
    payload = q.get("payload") or {}
    stem = (q.get("stem") or "").strip()
    if (kind not in {"calculation", "solution", "general", "fill", "short_answer"}
            or not stem or "\n" in stem or q.get("options") or q.get("passage_id")
            or q.get("subparts") or q.get("media") or q.get("answer_lines") is not None
            or q.get("answer_area") is not None or payload.get("answer_area") is not None
            or payload.get("subparts") or payload.get("content") or payload.get("work_lines")
            or q.get("qtype") in {"writing", "true_false", "choice"}
            or _COMPLEX.search(stem) or re.search(r"\\(?:begin|dfrac|overbrace)|\$\$", stem)):
        return None
    plain = stem.replace("$", "")
    # Count rendered operators rather than command names when fitting simple expressions.
    plain = re.sub(r"\\(times|div|cdot|sqrt|frac|pi)\b", lambda m: {
        "times": "×", "div": "÷", "cdot": "·", "sqrt": "√", "frac": "F", "pi": "π"
    }[m[1]], plain)
    plain = re.sub(r"\s+", "", plain)
    # Numerator and denominator share horizontal space. Leave nested constructs conservative.
    fitted = re.sub(r"F\{([^{}]+)\}\{([^{}]+)\}", lambda m: "F" * (1 + max(len(m[1]), len(m[2]))), plain)
    width = sum(2 if "\u3400" <= ch <= "\u9fff" else 1 for ch in fitted)
    score = q.get("points_value") or 0
    task = context + "\n" + stem
    if _PROCESS.search(task) and width <= 46 and score <= 5:
        return Grid(2, 46 if re.search("验算|化简求值", task) else 37)
    if width > 26 or score > 3 or _COMPLEX.search(context):
        return None
    expression = bool(_EXPRESSION.fullmatch(plain) and re.search(r"[÷×·+\-−*/^²³√]|[A-Za-zπ].*[=＝]", plain))
    numeric_only = bool(expression and not re.search(r"[a-zA-Zπ√²³^]", plain))
    if _DIRECT.search(task) or (numeric_only and re.search(r"[=＝][_＿]*$", plain)):
        return Grid(4 if width <= 11 else 3, 11)
    if expression and kind in {"solution", "calculation"} and re.search(r"[=＝]", plain):
        return Grid(2, 37)
    return None


def grid_runs(bundles, kind, context):
    """Preserve group boundaries except between adjacent independent grid cells."""
    pending = []
    active = None
    for bundle in bundles:
        if bundle.get("passage_body") or any(q.get("passage_id") for q in bundle["questions"]):
            if pending:
                yield {"questions": pending, "grid": active}
                pending = []
            yield bundle
            continue
        for q in bundle["questions"]:
            grid = grid_for(q, kind, context)
            if pending and (not grid or grid.height_mm != active.height_mm):
                yield {"questions": pending, "grid": active}
                pending = []
            if grid:
                active = Grid(min(grid.columns, active.columns), grid.height_mm) if pending else grid
                pending.append(q)
            else:
                yield {"questions": [q]}
    if pending:
        yield {"questions": pending, "grid": active}
