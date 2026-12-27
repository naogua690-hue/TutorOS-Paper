"""Media for stem verifier."""
from __future__ import annotations

import re
from typing import Any


_FIG_REF_RE = re.compile(
    r"(?:如图所示"
    r"|如图\s*\d+"
    r"|如图\s*[（(]\s*\d+\s*[）)]"
    r"|如图(?:中|[甲乙丙丁])"
    r"|如图(?=[，,。：:、\s]|$)"
    r"|如下图(?:为|示|所示)?"
    r"|下图(?:为|示|所示)?"
    r"|见下图|看(?:线段|实物)?图列式|看图计算|观察下图"
    r"|根据下?图"
    r"|右图|左图"
    r"|图\s*[甲乙丙丁\d]+\s*(?:所示|中|为)"
    r"|(?:时间轴|年代尺|示意图|柱状图|折线图|流程图|结构图|分布图|坐标图|函数图像?|图示)(?:如下|如图所示|如图)"
    r"|见(?:时间轴|年代尺|示意图|柱状图|折线图|流程图|结构图)"
    r"|(?:阅读|结合|根据|参考|对照|观察|依托|借助)(?:下列|上述|以上|以下|所给)?(?:材料[^，。；\n]{0,12}?(?:和|与|及))?(?:时间轴|年代尺|示意图|柱状图|折线图|流程图|结构图|分布图|坐标图|函数图像?|思维导图)"
    r"|(?:下列|上述|以下|所给|本)(?:时间轴|年代尺))"
)
_NO_DIAGRAM_NEGATION_RE = re.compile(
    r"(?:无[须需](?:额外)?(?:配图|插图|附图|画图|看图|参考图)"
    r"|不需要(?:额外)?(?:配图|插图|附图|画图)"
    r"|不(?:用|必)?配图"
    r"|文字描述无[须需](?:额外)?配图"
    r"|纯文字(?:描述)?(?:无[须需]|不)配图"
    r"|不依赖(?:配图|图示))"
)
_TIMELINE_ONLY_REF_RE = re.compile(
    r"(?:(?:时间轴|年代尺)(?:如下|如图所示|如图)"
    r"|见(?:时间轴|年代尺)"
    r"|(?:阅读|结合|根据|参考|对照|观察|依托|借助)(?:下列|上述|以上|以下|所给)?(?:材料[^，。；\n]{0,12}?(?:和|与|及))?(?:时间轴|年代尺)"
    r"|(?:下列|上述|以下|所给|本)(?:时间轴|年代尺))"
)
_TIMELINE_ENTRY_RE = re.compile(r"(?:\d{3,4}\s*年[^\n]{0,40}(?:[→—\-–]{1,3}|->)|[→⟶⇒])")
_TIMELINE_YEAR_NODE_RE = re.compile(r"(?:公元前?\s*\d{1,4}\s*年|前\s*\d{2,4}\s*年|\d{3,4}\s*年)")


def _has_inline_text_timeline(text: str) -> bool:
    s = str(text or "")
    if not s:
        return False
    if len(_TIMELINE_ENTRY_RE.findall(s)) >= 2:
        return True
    # Also accept explicit text timeline blocks listing >=3 chronological year nodes under a timeline header.
    if re.search(r"(?:时间轴|年代尺)", s):
        for ln in s.splitlines():
            if len(_TIMELINE_YEAR_NODE_RE.findall(ln)) >= 3:
                return True
    return False


def _stem_requires_diagram(text: str, context_text: str = "") -> bool:
    """Return True iff text references a figure without an explicit no-diagram negation."""
    s = str(text or "")
    combined = f"{s}\n{context_text}" if context_text else s
    if not s or _NO_DIAGRAM_NEGATION_RE.search(combined):
        return False
    if not _FIG_REF_RE.search(s):
        return False
    # If the only visual reference is a timeline and an inline text timeline is present in stem or passage, do not flag.
    non_timeline = _TIMELINE_ONLY_REF_RE.sub("", s)
    if non_timeline != s and not _FIG_REF_RE.search(non_timeline) and _has_inline_text_timeline(combined):
        return False
    return True


_TABLE_REF_RE = re.compile(
    r"(?:按表中(?:条件|数据|信息|内容)?"
    r"|如下表(?:所示|数据)?"
    r"|下表(?!面)(?:为|中|是|记录|给出|所示)?"
    r"|见下表(?!面)"
    r"|表格中"
    r"|表格(?:数据|如下|所示)"
    r"|据表(?!面)(?:中|可知|数据)?"
    r"|根据(?:上|下|左|右)?表(?!面)(?:中|数据|信息)?"
    r"|表中(?:数据|条件|信息|记录|所示))"
)
_NO_TABLE_NEGATION_RE = re.compile(
    r"(?:无[须需](?:额外)?(?:配表|附表|列表|表格)"
    r"|不需要(?:额外)?(?:配表|附表|表格)"
    r"|不(?:用|必)?配表"
    r"|不依赖(?:表格|附表))"
)
_MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{0,}:?\s*\|?\s*$", re.MULTILINE)
_MD_TABLE_ROW_RE = re.compile(r"^\s*\|[^|\n]+\|[^|\n]+(?:\|[^|\n]*)*$", re.MULTILINE)
_HUMANITIES_GATE_SUBJECTS = frozenset(
    {"chinese", "english", "social", "zj_social", "history", "politics", "morality"}
)


def _stem_requires_table(text: str) -> bool:
    """Return True iff text references a table without an explicit no-table negation."""
    s = str(text or "")
    if not s or _NO_TABLE_NEGATION_RE.search(s):
        return False
    return bool(_TABLE_REF_RE.search(s))


def _media_has_table(media_list: Any) -> bool:
    if not isinstance(media_list, list):
        return False
    for m in media_list:
        if not isinstance(m, dict):
            continue
        if str(m.get("type") or "").strip().lower() == "table":
            rows = m.get("rows")
            if isinstance(rows, list) and len(rows) > 0:
                return True
    return False


def _text_has_table_payload(text: str) -> bool:
    s = str(text or "")
    if not s:
        return False
    if _MD_TABLE_SEP_RE.search(s) or len(_MD_TABLE_ROW_RE.findall(s)) >= 2:
        return True
    if "<table" in s.lower():
        return True
    # Borderless pipe tables (e.g. "实验次数 | R/Ω | U/V | I/A\n1 | 5 | 3.0 | 0.60"):
    # require consistent column count across consecutive rows (>=2 rows for >=3 cols, >=3 rows for 2 cols).
    pipe_run = 0
    prev_pipe_cols = 0
    for ln in s.splitlines():
        st = ln.strip()
        if not st or "|" not in st:
            pipe_run = 0
            prev_pipe_cols = 0
            continue
        cells = [c.strip() for c in st.strip("|").split("|")]
        non_empty = [c for c in cells if c]
        if len(cells) >= 2 and len(non_empty) >= 2:
            if prev_pipe_cols == len(cells):
                pipe_run += 1
            else:
                pipe_run = 1
                prev_pipe_cols = len(cells)
            if pipe_run >= (2 if len(cells) >= 3 else 3):
                return True
        else:
            pipe_run = 0
            prev_pipe_cols = 0
    # Tab or fullwidth-space tabular blocks (>=2 consecutive structured data rows)
    tab_run = 0
    for ln in s.splitlines():
        st = ln.strip()
        if not st:
            tab_run = 0
            continue
        cols = [c for c in re.split(r"\t+|\u3000+", st) if c.strip()]
        if len(cols) >= 2 and ("\t" in st or "\u3000" in st):
            tab_run += 1
            if tab_run >= 3:
                return True
        else:
            tab_run = 0
    return False


def _has_bound_table(q: dict[str, Any], grp: dict[str, Any]) -> bool:
    if _media_has_table(q.get("media")) or _media_has_table(grp.get("media")):
        return True
    payload = q.get("payload") or {}
    if isinstance(payload, dict) and _media_has_table(payload.get("content")):
        return True
    for sp in (q.get("subparts") or []):
        if isinstance(sp, dict):
            if _media_has_table(sp.get("media")):
                return True
            if _text_has_table_payload(str(sp.get("stem") or sp.get("text") or "")):
                return True
    if _text_has_table_payload(str(q.get("stem") or "")) or _text_has_table_payload(str(grp.get("passage_body") or "")):
        return True
    return False


def _media_has_visual(media_list: Any) -> bool:
    if not isinstance(media_list, list):
        return False
    for m in media_list:
        if not isinstance(m, dict):
            continue
        if str(m.get("alt") or "").lstrip().startswith("【教师解析图】"):
            continue
        mtype = str(m.get("type") or "").strip().lower()
        if mtype in ("image", "svg", "diagram", "figure"):
            return True
        if any(bool(m.get(k)) for k in ("asset_id", "svg", "data_url", "src", "path")):
            if mtype != "table":
                return True
    return False


def _has_bound_diagram(q: dict[str, Any], grp: dict[str, Any]) -> bool:
    if _media_has_visual(q.get("media")) or _media_has_visual(grp.get("media")):
        return True
    payload = q.get("payload") or {}
    if isinstance(payload, dict):
        if _media_has_visual(payload.get("content")):
            return True
    if any(_media_has_visual(p.get("media")) for p in q.get("subparts") or [] if isinstance(p, dict)):
        return True
    return False
