"""STEM Paper Verification Engine (M4):
- Layer 2: Deterministic hard gates (P0 / P1)
- Layer 1: Answer-stripped blind-solve preparation & comparison (MATCH / MISMATCH / UNSOLVABLE / NEEDS_HUMAN)
- Layer 3: High-risk human 2-minute spot-check list generator (Markdown + JSON)
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import html
import json
import re
from typing import Any

from backend.docx_helpers import LITERAL_NEWLINE_RE
from backend.math_verify import equation_answer_error, expression, normalize_math


_FIG_REF_RE = re.compile(
    r"(?:如图所示"
    r"|如图\s*\d+"
    r"|如图\s*[（(]\s*\d+\s*[）)]"
    r"|如图(?:中|[甲乙丙丁])"
    r"|如图(?=[，,。：:、\s]|$)"
    r"|如下图(?:为|示|所示)?"
    r"|下图(?:为|示|所示)?"
    r"|见下图"
    r"|根据下?图"
    r"|右图|左图"
    r"|图\s*[甲乙丙丁\d]+\s*(?:所示|中|为))"
)
_NO_DIAGRAM_NEGATION_RE = re.compile(
    r"(?:无[须需](?:额外)?(?:配图|插图|附图|画图|看图|参考图)"
    r"|不需要(?:额外)?(?:配图|插图|附图|画图)"
    r"|不(?:用|必)?配图"
    r"|文字描述无[须需](?:额外)?配图"
    r"|纯文字(?:描述)?(?:无[须需]|不)配图"
    r"|不依赖(?:配图|图示))"
)


def _stem_requires_diagram(text: str) -> bool:
    """Return True iff text references a figure without an explicit no-diagram negation."""
    s = str(text or "")
    if not s or _NO_DIAGRAM_NEGATION_RE.search(s):
        return False
    return bool(_FIG_REF_RE.search(s))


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
_MD_TABLE_ROW_RE = re.compile(r"^\s*\|[^|\n]+\|[^|\n]*$", re.MULTILINE)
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
_DECLARED_TOTAL_RE = re.compile(r"(?:满分|总分|共)\s*(\d+(?:\.\d+)?)\s*分|[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[)）]")
_LEADING_QNO_RE = re.compile(r"^\s*(\d+)\s*[.．、)）]")
_CHOICE_SECTION_TYPES = frozenset({"choice", "reading", "cloze"})
_VALID_CHOICE_LETTERS = frozenset({"A", "B", "C", "D"})
_PROOF_RE = re.compile(r"(?:求证|证明(?:下列|结论)?|试证明|请证明)")
_GEOMETRY_RE = re.compile(
    r"(?:△|∠|⊙|⊥|∥|≌|≅|∽"
    r"|\\(?:triangle|bigtriangleup|angle|measuredangle|perp|parallel|nparallel|cong|odot|simeq)(?![A-Za-z])"
    r"|[A-Z]{2,4}\s*\\sim(?![A-Za-z])\s*[A-Z]{2,4}"
    r"|全等|相似|平行四边形|菱形|矩形|正方形|等腰三角形|直角三角形|圆周角|切线|勾股定理|三角形|四边形|梯形|垂线|中位线|角平分线|垂直平分线)"
)
_EXPERIMENT_RE = re.compile(
    r"(?:实验探究|探究实验|控制变量|实验装置|实验步骤|实验结论|实验现象|气密性|对照实验|对照组|误差分析|探究.{0,12}(?:因素|关系|规律|影响)|电路图|装置图)"
)
_UNSOLVABLE_HINT_RE = re.compile(r"(?:无解|条件不足|缺少条件|无法求解|无法确定|缺图|无图无法作答|题干矛盾|信息不足)")
_SUBJECTIVE_QTYPES = frozenset({"solution", "short_answer", "writing", "essay", "proof", "experiment"})


def _to_decimal(val: Any) -> Decimal | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float, Decimal)):
        try:
            d = Decimal(str(val))
            return d if d >= 0 else None
        except InvalidOperation:
            return None
    if isinstance(val, str) and val.strip():
        try:
            d = Decimal(val.strip())
            return d if d >= 0 else None
        except InvalidOperation:
            return None
    return None


def _num(d: Decimal) -> int | float:
    return int(d) if d == d.to_integral_value() else float(d)


def _normalize_option_item(opt: Any, idx: int) -> tuple[str, str]:
    if isinstance(opt, dict):
        key = str(opt.get("key") or chr(65 + idx)).strip().upper().rstrip(".．、")
        text = str(opt.get("text") or "").strip()
        return key, text
    raw = str(opt or "").strip()
    m = re.match(r"^\s*([A-Ha-h])\s*[.．、:：]\s*(.*)$", raw)
    if m:
        return m.group(1).upper(), m.group(2).strip()
    return chr(65 + idx), raw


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


def _is_choice_question(q: dict[str, Any], sec_type: str) -> bool:
    qtype = str(q.get("qtype") or "").strip().lower()
    if qtype in ("true_false", "tf") or sec_type == "true_false":
        return False
    if qtype == "choice" or sec_type in _CHOICE_SECTION_TYPES:
        return True
    return False


def _iter_questions(paper_doc: dict[str, Any]):
    """Yield normalized question descriptors in document order."""
    seq = 0
    for sec_idx, sec in enumerate(paper_doc.get("sections") or []):
        sec_id = str(sec.get("id") or f"sec_{sec_idx + 1}")
        sec_title = str(sec.get("title") or f"大题 {sec_idx + 1}")
        sec_type = str(sec.get("section_type") or "general").strip().lower()
        score_each = _to_decimal(sec.get("score_each"))
        for grp_idx, grp in enumerate(sec.get("groups") or []):
            grp_id = str(grp.get("id") or f"{sec_id}_g_{grp_idx + 1}")
            grp_label = str(grp.get("label") or "")
            passage = str(grp.get("passage_body") or "")
            for q_idx, q in enumerate(grp.get("questions") or []):
                seq += 1
                qid = str(q.get("id") or f"{grp_id}_q_{q_idx + 1}")
                pts = _to_decimal(q.get("points_value"))
                if pts is None:
                    pts = _to_decimal(q.get("points"))
                if pts is None:
                    pts = score_each
                if pts is None:
                    parts = [_to_decimal(p.get("points_value")) for p in (q.get("subparts") or []) if isinstance(p, dict)]
                    if parts and None not in parts:
                        pts = sum(parts, Decimal("0"))
                explicit_no: int | None = None
                for k in ("original_number", "number", "question_no"):
                    v = q.get(k)
                    if isinstance(v, int) and not isinstance(v, bool):
                        explicit_no = v
                        break
                    if isinstance(v, str) and v.strip().isdigit():
                        explicit_no = int(v.strip())
                        break
                if explicit_no is None:
                    m_no = _LEADING_QNO_RE.match(str(q.get("stem") or ""))
                    if m_no:
                        explicit_no = int(m_no.group(1))
                yield {
                    "seq_no": seq,
                    "explicit_no": explicit_no,
                    "question_no": explicit_no if explicit_no is not None else seq,
                    "question_id": qid,
                    "section_id": sec_id,
                    "section_title": sec_title,
                    "section_type": sec_type,
                    "group_id": grp_id,
                    "group_label": grp_label,
                    "passage_body": passage,
                    "points": pts,
                    "question": q,
                    "group": grp,
                    "section": sec,
                }


_FORBIDDEN_ASCII_STOPWORDS = frozenset(
    {"have", "has", "had", "be", "been", "being", "is", "are", "was", "were", "do", "does", "did", "done", "would", "will", "that", "which", "who", "if"}
)


def _expand_forbidden_terms(raw_topics: list[str]) -> list[tuple[str, str]]:
    """Expand forbidden topic descriptors into (display_topic, search_term) pairs."""
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for raw in raw_topics:
        topic = str(raw or "").strip()
        if len(topic) < 2:
            continue
        # Extract main text before parentheses and parenthetical aliases
        paren_matches = re.findall(r"[（(]([^()（）]+)[)）]", topic)
        base = re.sub(r"[（(][^()（）]+[)）]", "", topic).strip()
        candidates = [topic]
        if base and len(base) >= 2:
            candidates.append(base)
        for pm in paren_matches:
            for sub in re.split(r"[/、,，;；]", pm):
                token = sub.strip()
                if len(token) >= 2:
                    candidates.append(token)
        # Also split base on '/' or '与' ONLY when parts are substantial (>=3 CJK chars)
        for part in re.split(r"[/、]", base):
            part = part.strip()
            if len(part) >= 2:
                candidates.append(part)
        for cand in candidates:
            if cand.lower() in _FORBIDDEN_ASCII_STOPWORDS:
                continue
            key = (topic, cand.lower())
            if key not in seen:
                seen.add(key)
                pairs.append((topic, cand))
    return pairs


def _matches_term(haystack: str, term: str) -> bool:
    if not haystack or not term or len(term) < 2:
        return False
    # For pure ASCII tokens (like sin, cos, tan, mol), use word boundaries to prevent substring false positives
    if re.fullmatch(r"[A-Za-z0-9_.\s=+-]+", term):
        return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])", haystack, re.IGNORECASE))
    return term.lower() in haystack.lower()


def _extract_declared_total(paper_doc: dict[str, Any], override: float | int | None = None) -> Decimal | None:
    if override is not None:
        return _to_decimal(override)
    meta = paper_doc.get("meta") or {}
    for key in ("declared_total_score", "total_score", "target_total", "max_score"):
        d = _to_decimal(meta.get(key))
        if d is not None and d > 0:
            return d
    spec = paper_doc.get("spec") or {}
    if isinstance(spec, dict):
        d = _to_decimal(spec.get("targetTotal") or spec.get("target_total"))
        if d is not None and d > 0:
            return d
    for field in ("title", "subtitle"):
        txt = str(meta.get(field) or "")
        m = _DECLARED_TOTAL_RE.search(txt)
        if m:
            val = m.group(1) or m.group(2)
            d = _to_decimal(val)
            if d is not None and d > 0:
                return d
    return None


def _collect_forbidden_topics(paper_doc: dict[str, Any], extra: list[str] | None = None) -> list[str]:
    topics: list[str] = []
    if extra:
        topics.extend(str(t) for t in extra if str(t or "").strip())
    for container in (paper_doc.get("meta") or {}, paper_doc.get("spec") or {}):
        if not isinstance(container, dict):
            continue
        scope = container.get("scope") or {}
        if isinstance(scope, dict):
            for k in ("forbiddenTopics", "forbidden_topics", "customForbiddenTopics", "custom_forbidden_topics"):
                vals = scope.get(k)
                if isinstance(vals, list):
                    topics.extend(str(v) for v in vals if str(v or "").strip())
    deduped: list[str] = []
    seen: set[str] = set()
    for t in topics:
        s = t.strip()
        if s and s not in seen:
            seen.add(s)
            deduped.append(s)
    return deduped


def _question_full_text(item: dict[str, Any], *, include_answers: bool = True) -> str:
    q = item["question"]
    parts = [
        item["passage_body"],
        str(q.get("stem") or ""),
        *[
            _normalize_option_item(o, idx)[1]
            for idx, o in enumerate(q.get("options") or [])
        ],
        *[
            str(sp.get("stem") or sp.get("text") or "")
            for sp in (q.get("subparts") or [])
            if isinstance(sp, dict)
        ],
    ]
    if include_answers:
        parts.extend(str(a or "") for a in (q.get("answers") or []))
        parts.append(str(q.get("explanation") or ""))
    return "\n".join(p for p in parts if p)


# =============================================================================
# Layer 2: Deterministic Hard Gates (P0 / P1)
# =============================================================================

def verify_deterministic_gates(
    paper_doc: dict[str, Any],
    *,
    forbidden_topics: list[str] | None = None,
    declared_total_score: float | int | None = None,
    expected_question_numbers: list[int] | None = None,
) -> dict[str, Any]:
    """Run Layer 2 deterministic STEM hard gates on a PaperDocument."""
    issues: list[dict[str, Any]] = []

    def add_issue(
        severity: str,
        code: str,
        message: str,
        *,
        question_no: int | None = None,
        question_id: str | None = None,
        section_id: str | None = None,
    ) -> None:
        issues.append(
            {
                "severity": severity,
                "code": code,
                "question_no": question_no,
                "question_id": question_id,
                "section_id": section_id,
                "message": message,
            }
        )

    items = list(_iter_questions(paper_doc))
    all_forbidden = _collect_forbidden_topics(paper_doc, forbidden_topics)
    forbidden_pairs = _expand_forbidden_terms(all_forbidden)
    subject_id = str((paper_doc.get("meta") or {}).get("subject_id") or "").strip().lower()
    is_humanities = subject_id in _HUMANITIES_GATE_SUBJECTS
    conflict_unparsed_by_qid: dict[str, list[str]] = {}
    for ub in (paper_doc.get("unparsed_blocks") or []):
        if not isinstance(ub, dict):
            continue
        reason = str(ub.get("reason") or "")
        if "冲突选项" in reason or "选项冲突" in reason:
            aid = str(ub.get("after_id") or "")
            if aid:
                conflict_unparsed_by_qid.setdefault(aid, []).append(reason)

    computed_total = Decimal("0")
    explicit_numbers: list[int] = []
    checked_passage_groups: set[str] = set()

    for item in items:
        q = item["question"]
        grp = item["group"]
        q_no = item["question_no"]
        qid = item["question_id"]
        sec_id = item["section_id"]
        sec_type = item["section_type"]

        if item["explicit_no"] is not None:
            explicit_numbers.append(item["explicit_no"])

        stem = str(q.get("stem") or "")
        subparts = [sp for sp in (q.get("subparts") or []) if isinstance(sp, dict)]
        subpart_text = " ".join(str(sp.get("stem") or sp.get("text") or "") for sp in subparts)
        stem_with_sub = f"{stem}\n{subpart_text}".strip()

        # 1. P0 (single-question): Stem references figure ("如图/如图所示" etc.) without bound image/SVG
        if (_stem_requires_diagram(stem_with_sub) or _stem_requires_diagram(str(grp.get("passage_body") or ""))) and not _has_bound_diagram(q, grp):
            add_issue(
                "P0",
                "missing_diagram",
                f"第 {q_no} 题题干引用了图形（如图/如图所示等），但未绑定图片或 SVG 题图（单题未就绪）。",
                question_no=q_no,
                question_id=qid,
                section_id=sec_id,
            )

        # 1b. P0 (single-question): Stem references table ("如下表/按表中条件" etc.) without table payload
        if (_stem_requires_table(stem_with_sub) or _stem_requires_table(str(grp.get("passage_body") or ""))) and not _has_bound_table(q, grp):
            add_issue(
                "P0",
                "missing_table",
                f"第 {q_no} 题题干引用了表格（如下表/按表中条件等），但未附表格数据（单题未就绪）。",
                question_no=q_no,
                question_id=qid,
                section_id=sec_id,
            )

        # 1c. P0 (single-question Fail-Closed): Conflicting option sets recorded on this question
        if qid in conflict_unparsed_by_qid:
            add_issue(
                "P0",
                "option_conflict",
                f"第 {q_no} 题存在两套冲突选项（{conflict_unparsed_by_qid[qid][0]}），已阻断静默覆盖，请人工核对。",
                question_no=q_no,
                question_id=qid,
                section_id=sec_id,
            )

        # 2. P0/P1: Choice question integrity (4 options, no duplicates, answer in A-D)
        if _is_choice_question(q, sec_type):
            raw_opts = q.get("options") or []
            norm_opts = [_normalize_option_item(o, idx) for idx, o in enumerate(raw_opts)]
            if len(norm_opts) < 4:
                add_issue(
                    "P0",
                    "insufficient_options",
                    f"第 {q_no} 题为选择题，但选项不足 4 项（当前 {len(norm_opts)} 项）。",
                    question_no=q_no,
                    question_id=qid,
                    section_id=sec_id,
                )
            keys = [k for k, _ in norm_opts]
            if len(keys) != len(set(keys)):
                add_issue(
                    "P0",
                    "duplicate_option_key",
                    f"第 {q_no} 题存在重复的选项字母（{keys}）。",
                    question_no=q_no,
                    question_id=qid,
                    section_id=sec_id,
                )
            norm_texts = [re.sub(r"\s+", "", t).lower() for _, t in norm_opts if t.strip()]
            if len(norm_texts) != len(set(norm_texts)):
                add_issue(
                    "P1",
                    "duplicate_option_text",
                    f"第 {q_no} 题存在重复的选项内容，请核对去重。",
                    question_no=q_no,
                    question_id=qid,
                    section_id=sec_id,
                )
            answers = [str(a or "").strip().upper() for a in (q.get("answers") or []) if str(a or "").strip()]
            if not answers:
                add_issue(
                    "P0",
                    "invalid_choice_answer",
                    f"第 {q_no} 题为选择题但缺少标准答案。",
                    question_no=q_no,
                    question_id=qid,
                    section_id=sec_id,
                )
            else:
                valid_set = set(keys) if keys else set(_VALID_CHOICE_LETTERS)
                bad_ans: list[str] = []
                for ans in answers:
                    cleaned = re.sub(r"[\s.．、,，;；]+", "", ans)
                    # Allow single or multi-choice combinations within the question's actual option keys
                    if not cleaned or len(set(cleaned)) != len(cleaned) or any(ch not in valid_set for ch in cleaned):
                        bad_ans.append(ans)
                if bad_ans:
                    add_issue(
                        "P0",
                        "invalid_choice_answer",
                        f"第 {q_no} 题选择题答案 {bad_ans} 不在合法选项 A–D 范围内。",
                        question_no=q_no,
                        question_id=qid,
                        section_id=sec_id,
                    )

        # 3. Sub-score sum & subpart score consistency
        pts = item["points"]
        if pts is not None:
            computed_total += pts
            sub_pts = [
                _to_decimal(sp.get("points_value") if sp.get("points_value") is not None else sp.get("points"))
                for sp in subparts
            ]
            if sub_pts and all(p is not None for p in sub_pts):
                sub_sum = sum(p for p in sub_pts if p is not None)
                if abs(sub_sum - pts) > Decimal("0.01"):
                    add_issue(
                        "P1",
                        "subpart_score_mismatch",
                        f"第 {q_no} 题各小题分值之和（{_num(sub_sum)} 分）与本题分值（{_num(pts)} 分）不符。",
                        question_no=q_no,
                        question_id=qid,
                        section_id=sec_id,
                    )

        # 4. P0: Forbidden out-of-scope topic hits
        if forbidden_pairs:
            full_text = _question_full_text(item, include_answers=True)
            hit_topics: set[str] = set()
            for display_topic, term in forbidden_pairs:
                if display_topic in hit_topics:
                    continue
                if _matches_term(full_text, term):
                    hit_topics.add(display_topic)
                    add_issue(
                        "P0",
                        "forbidden_topic_hit",
                        f"第 {q_no} 题命中禁考超纲知识点「{display_topic}」（匹配词：{term}）。",
                        question_no=q_no,
                        question_id=qid,
                        section_id=sec_id,
                    )

        # 5. Reuse deterministic equation solver sanity check for STEM subjects only (never misfire on humanities)
        if not is_humanities and not _is_choice_question(q, sec_type):
            eq_err = equation_answer_error(stem, [str(a or "") for a in (q.get("answers") or [])])
            if eq_err:
                add_issue(
                    "P0",
                    "math_answer_contradiction",
                    f"第 {q_no} 题方程验算不一致：{eq_err}",
                    question_no=q_no,
                    question_id=qid,
                    section_id=sec_id,
                )

        # 5b. P1: Detect unescaped non-LaTeX literal '\n' leaks across question/passage fields
        leak_fields: list[str] = []
        if LITERAL_NEWLINE_RE.search(stem_with_sub):
            leak_fields.append("题干")
        if any(
            LITERAL_NEWLINE_RE.search(str(o.get("text") if isinstance(o, dict) else o or ""))
            for o in (q.get("options") or [])
        ):
            leak_fields.append("选项")
        if any(LITERAL_NEWLINE_RE.search(str(a or "")) for a in (q.get("answers") or [])):
            leak_fields.append("答案")
        if LITERAL_NEWLINE_RE.search(str(q.get("explanation") or "")):
            leak_fields.append("解析")
        if any(LITERAL_NEWLINE_RE.search(str(r or "")) for r in (q.get("rubric") or [])):
            leak_fields.append("评分")
        grp_id = str(grp.get("id") or f"grp_for_{qid}")
        if grp_id not in checked_passage_groups:
            checked_passage_groups.add(grp_id)
            if LITERAL_NEWLINE_RE.search(str(grp.get("passage_body") or "")):
                leak_fields.append("材料")
        if leak_fields:
            add_issue(
                "P1",
                "literal_newline_leak",
                f"第 {q_no} 题（{'/'.join(leak_fields)}）包含未还原的字面量 \\n，请还原为真实换行。",
                question_no=q_no,
                question_id=qid,
                section_id=sec_id,
            )

    # 5c. P1: English essay claims "开头已给出 / 开头和结尾已给出 / 开头如下" without actual English opening scaffold
    from backend.draft_check import has_missing_english_essay_scaffold
    essay_subj = str((paper_doc.get("meta") or {}).get("subject_id") or "").strip().lower()
    for item in items:
        q = item["question"]
        q_no = item["question_no"]
        qid = item["question_id"]
        sec_id = item["section_id"]
        sec_type = item["section_type"]
        qtype = str(q.get("qtype") or "").strip().lower()
        if sec_type != "writing" and qtype != "writing":
            continue
        stem = str(q.get("stem") or "")
        grp_passage = str((item.get("group") or {}).get("passage_body") or "")
        if essay_subj == "english" or re.search(r"英语|英文|笔友|词数\s*\d+|words", stem, re.I):
            if has_missing_english_essay_scaffold(stem, grp_passage):
                add_issue(
                    "P1",
                    "essay_scaffold_missing",
                    f"第 {q_no} 题作文题干声明「开头/结尾已给出」，但题干中未提供实际英文开头句（脚手架缺失），请补全英文开头句或删去该表述。",
                    question_no=q_no,
                    question_id=qid,
                    section_id=sec_id,
                )

    # 6. P0: Question number continuity check
    nums_to_check: list[int] = []
    if expected_question_numbers is not None:
        nums_to_check = list(expected_question_numbers)
    elif isinstance((paper_doc.get("meta") or {}).get("original_numbers"), list):
        nums_to_check = [
            int(n)
            for n in (paper_doc.get("meta") or {}).get("original_numbers", [])
            if isinstance(n, int) and not isinstance(n, bool)
        ]
    elif explicit_numbers and len(explicit_numbers) == len(items):
        nums_to_check = explicit_numbers
    elif explicit_numbers:
        # Partial explicit numbers (e.g. some questions carry explicit numbering that jumps)
        nums_to_check = explicit_numbers

    if nums_to_check:
        expected_seq = list(range(1, len(nums_to_check) + 1))
        if nums_to_check != expected_seq:
            add_issue(
                "P0",
                "non_continuous_numbering",
                f"全卷题号不连续：期望 {expected_seq[0]}–{expected_seq[-1]} 连续递增，实际为 {nums_to_check}。",
            )

    # 7. P0: Computed sub-score sum vs declared total score
    declared_total = _extract_declared_total(paper_doc, declared_total_score)
    if declared_total is not None and abs(computed_total - declared_total) > Decimal("0.01"):
        add_issue(
            "P0",
            "score_sum_mismatch",
            f"各题小分总和（{_num(computed_total)} 分）与试卷声明总分（{_num(declared_total)} 分）不符。",
        )

    p0_count = sum(1 for i in issues if i["severity"] == "P0")
    p1_count = sum(1 for i in issues if i["severity"] == "P1")
    unready_question_ids = sorted(
        {str(i["question_id"]) for i in issues if i["severity"] == "P0" and i.get("question_id")}
    )
    unready_question_nos = sorted(
        {int(i["question_no"]) for i in issues if i["severity"] == "P0" and isinstance(i.get("question_no"), int)}
    )
    return {
        "passed": p0_count == 0,
        "p0_count": p0_count,
        "p1_count": p1_count,
        "issues": issues,
        "summary": {
            "question_count": len(items),
            "computed_total_score": _num(computed_total),
            "declared_total_score": _num(declared_total) if declared_total is not None else None,
            "unready_question_ids": unready_question_ids,
            "unready_question_nos": unready_question_nos,
            "gate_profile": "humanities" if is_humanities else "stem",
        },
    }


# =============================================================================
# Layer 1: Answer-Stripped Blind Solve Preparation & Comparison
# =============================================================================

_ANSWER_KEYS_TO_STRIP = (
    "answers",
    "answer",
    "explanation",
    "rubric",
    "solution",
    "scoring_rubric",
    "teacher_notes",
    "reference_answer",
)


def strip_answers_for_blind_solve(paper_doc: dict[str, Any]) -> dict[str, Any]:
    """Strip all answers, explanations, rubrics, raw sources, and unparsed blocks from paper_doc for independent blind solving."""
    stripped = deepcopy(paper_doc)
    if isinstance(stripped.get("raw_source"), str):
        stripped["raw_source"] = ""
    for src in stripped.get("sources") or []:
        if isinstance(src, dict):
            src["raw_source"] = ""
    stripped["unparsed_blocks"] = []
    questions_out: list[dict[str, Any]] = []
    prompt_lines: list[str] = [
        "请作为独立阅卷专家，严格仅依据以下剥离答案/解析/评分后的纯题干独立作答每一题，严禁参考或猜测原卷参考答案。",
        "涉及数值计算、方程求解、函数最值、几何坐标验算或物理/化学定量计算时，请使用独立 Python/SymPy 脚本实算并将结构化 JSON 直接填入 script_output（严禁口算覆写脚本结论）。",
        "若某题条件不足、缺图无法求解、几何/代数命题存在反例或本身无解，请将 status 设为 UNSOLVABLE 并在 script_output 中标注 assertions_passed=false 与 counterexample_found=true；若为纯开放/文字论述题请将 status 设为 NEEDS_HUMAN。",
        '请以 JSON 数组返回：[{"question_no": 1, "answer": "最终答案", "status": "SOLVED|UNSOLVABLE|NEEDS_HUMAN", "reasoning": "简明依据", "script_output": {"question_no": 1, "computed_answer": "脚本实算答案", "assertions_passed": true, "counterexample_found": false, "evidence": "可选实算证据"}}]',
        "",
    ]

    title = str((stripped.get("meta") or {}).get("title") or "待盲解试卷")
    prompt_lines.append(f"【试卷标题】{title}")

    seq = 0
    for sec in stripped.get("sections") or []:
        sec_title = str(sec.get("title") or "")
        sec_type = str(sec.get("section_type") or "general")
        prompt_lines.append(f"\n### {sec_title}（{sec_type}）")
        for grp in sec.get("groups") or []:
            passage = str(grp.get("passage_body") or "").strip()
            if passage:
                prompt_lines.append(f"【共享材料】\n{passage}")
            for q in grp.get("questions") or []:
                seq += 1
                # Strip all teacher fields from stripped copy
                for k in _ANSWER_KEYS_TO_STRIP:
                    if k in q:
                        if k in ("answers", "rubric"):
                            q[k] = []
                        elif k == "explanation":
                            q[k] = ""
                        else:
                            del q[k]
                payload = q.get("payload")
                if isinstance(payload, dict):
                    payload.pop("rubric", None)
                    payload.pop("answers", None)
                    payload.pop("explanation", None)
                clean_subparts = []
                for sp in q.get("subparts") or []:
                    if isinstance(sp, dict):
                        for k in _ANSWER_KEYS_TO_STRIP:
                            if k == "answers" and k in sp:
                                sp[k] = []
                            else:
                                sp.pop(k, None)
                        clean_subparts.append(sp)

                norm_opts = [
                    {"key": k, "text": t}
                    for k, t in (_normalize_option_item(o, idx) for idx, o in enumerate(q.get("options") or []))
                ]
                q_item = {
                    "question_no": seq,
                    "question_id": str(q.get("id") or f"q_{seq}"),
                    "section_title": sec_title,
                    "section_type": sec_type,
                    "qtype": str(q.get("qtype") or sec_type),
                    "stem": str(q.get("stem") or ""),
                    "options": norm_opts,
                    "subparts": clean_subparts,
                    "points": q.get("points_value") if q.get("points_value") is not None else sec.get("score_each"),
                    "has_media": _has_bound_diagram(q, grp),
                }
                if passage:
                    q_item["passage_body"] = passage
                questions_out.append(q_item)

                prompt_lines.append(f"{seq}. {q_item['stem']}")
                for opt in norm_opts:
                    prompt_lines.append(f"   {opt['key']}. {opt['text']}")
                for sp_idx, sp in enumerate(clean_subparts, 1):
                    sp_txt = str(sp.get("stem") or sp.get("text") or "").strip()
                    sp_pts = sp.get("points_value") if sp.get("points_value") is not None else sp.get("points")
                    if sp_txt:
                        pts_suffix = f"（{sp_pts:g}分）" if isinstance(sp_pts, (int, float)) else ""
                        prompt_lines.append(f"   ({sp_idx}) {sp_txt}{pts_suffix}")

    return {
        "paper_without_answers": stripped,
        "questions": questions_out,
        "blind_solve_prompt": "\n".join(prompt_lines),
        "script_output_contract": {
            "version": "1.0",
            "entry_fields": [
                "question_no",
                "computed_answer",
                "assertions_passed",
                "counterexample_found",
                "script_status",
                "evidence",
            ],
            "hard_rules": [
                "assertions_passed=false or truthy counterexample_found forces MISMATCH/UNSOLVABLE regardless of LLM free text or status",
                "computed_answer is compared directly against gold answers and cannot be overridden by LLM self-reported MATCH/SOLVED",
            ],
        },
    }


_LATEX_TEXT_CMD_RE = re.compile(r"\\(?:text|mathrm|operatorname|mathbf)\{([^{}]*)\}")
_LATEX_SIZE_CMD_RE = re.compile(r"\\(?:left|right|(?:[Bb]igg?)[lr]?)(?![A-Za-z])")
_SCRIPT_STATUS_LEAD_RE = re.compile(
    r"^(?:PROVED|VERIFIED|PROOF|命题(?:恒)?成立|证明(?:恒)?成立)\s*[:：]\s*",
    re.IGNORECASE,
)
_SUBPART_ANS_SPLIT_RE = re.compile(r"(?:^|[;；。\n])\s*[（(]\s*(\d{1,2})\s*[）)]\s*")
_CN_ANSWER_LEAD_RE = re.compile(
    r"^(?:"
    r"(?:原|该)?不等式(?:组)?的?解集"
    r"|解集"
    r"|(?:直线|函数|一次函数|正比例函数|反比例函数|二次函数|抛物线)(?:\s*[A-Za-z0-9_]{1,6})?\s*的?(?:函数)?解析式"
    r"|(?:函数)?(?:解析式|关系式|表达式)"
    r"|(?:与\s*[xyXY]\s*轴的?)?交点(?:坐标)?"
    r"|(?:所有)?(?:满足条件的?|符合条件的?|所求的?)?(?:点|顶点|交点|动点)(?:\s*[A-Za-z](?:_?\d)?)?\s*的?坐标"
    r"|(?:所有)?(?:满足条件的?|符合条件的?|所求的?)?坐标"
    r"|(?:[△∠⊙]?\s*[A-Za-z0-9_']{1,6}\s*的)(?:面积|周长|长度|长|高|底|半径|直径|度数|体积)"
    r")\s*(?:为|是|等于|[:：])\s*"
)
_EXPLANATORY_PAREN_REMARK_RE = re.compile(
    r"\s*[（(]\s*(?:其中|注\s*[:：]|此时|与点)[^()（）]*(?:\([^()]*\)[^()（）]*)*[)）]\s*$"
)
_EXPLANATORY_REJECT_RE = re.compile(
    r"(?:舍去|不合题意|不成立|矛盾|无解|反例|除外|不能|不满足|错误|false|fail)",
    re.IGNORECASE,
)
_ONE_SIDED_DOMAIN_NOTE_RE = re.compile(
    r"(?<=[\dA-Za-z])(?:\s*[（(]\s*[^()（）]*[<>]=?[^()（）]*[)）])"
)
_PROOF_PLACEHOLDER_RE = re.compile(
    r"^(?:见解析|略|证明略|证明见解析|详见解析|见解答|解答见解析|过程略|过程见解析)"
    r"(?:\s*[（(][^）)]*[）)])?\s*[。.]?$"
)
_COORD_PAIR_RE = re.compile(r"^(?:[A-Za-z](?:_?\d)?\s*)?\(\s*([^,，()]+)\s*[,，]\s*([^,，()]+)\s*\)$")
_SCI_NOTATION_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)[eE]([+-]?\d+)(?![A-Za-z0-9_])")
_UNICODE_SUB_TRANS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_UNICODE_SUP_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_UNICODE_SUP_RUN_RE = re.compile(r"[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+")
_TRAILING_UNIT_RE = re.compile(
    r"^(.*?)(?:"
    r"kg/m\^3|g/cm\^3|m/s\^2|m/s|km/h|N/kg|J/kg"
    r"|°C|℃|°"
    r"|cm\^3|cm\^2|mm\^2|m\^3|m\^2"
    r"|kPa|Pa|kΩ|Ω|mL|mA|mV|kV|kW|kg|mg|km|cm|mm|min|mmHg|yuan"
    r"|N|V|A|W|J|L|g|m|s|h|%"
    r"|元|本|个|度|小时|分钟|秒|米|厘米|克|千克|牛|帕|伏|安|欧"
    r")$"
)
_UNIT_SCALES_TO_BASE: dict[str, tuple[str, Decimal]] = {
    "m": ("length", Decimal("1")),
    "cm": ("length", Decimal("0.01")),
    "mm": ("length", Decimal("0.001")),
    "km": ("length", Decimal("1000")),
    "m^3": ("volume", Decimal("1")),
    "cm^3": ("volume", Decimal("0.000001")),
    "l": ("volume", Decimal("0.001")),
    "ml": ("volume", Decimal("0.000001")),
    "kg": ("mass", Decimal("1")),
    "g": ("mass", Decimal("0.001")),
    "mg": ("mass", Decimal("0.000001")),
    "kpa": ("pressure", Decimal("1000")),
    "pa": ("pressure", Decimal("1")),
    "kω": ("resistance", Decimal("1000")),
    "ω": ("resistance", Decimal("1")),
    "ma": ("current", Decimal("0.001")),
    "a": ("current", Decimal("1")),
    "mv": ("voltage", Decimal("0.001")),
    "kv": ("voltage", Decimal("1000")),
    "v": ("voltage", Decimal("1")),
    "kw": ("power", Decimal("1000")),
    "w": ("power", Decimal("1")),
    "kg/m^3": ("density", Decimal("1")),
    "g/cm^3": ("density", Decimal("1000")),
}
_VAR_PREFIX_RE = re.compile(
    r"^(?:"
    r"∠[A-Za-z0-9_]+"
    r"|(?:Area|Perimeter|Volume|T_stop|max\s+profit|min\s+cost|R_?[A-Za-z0-9]+|U_?\d+|I_?\d*|F_?[A-Za-z0-9]*|V_?[A-Za-z0-9]*|[A-Za-z]{1,4}(?:_?[0-9A-Za-z])?)"
    r")\s*=\s*",
    re.IGNORECASE,
)
_CN_QUANTITY_PREFIX_RE = re.compile(
    r"^(?:此时|最大|最小|最多|最少|总共|一共|共有|共|约|约为|大约|需要|还需|需|购进|装载|所受|受到|浸入|排开|自动停止加热时|电压表示数为?|电流表示数为?|水温为?|深度为?|压强为?|浮力为?|质量为?|体积为?|电阻为?|电流为?|电压为?|长度为?|面积为?|周长为?|高度为?|时间为?|温度为?|最多装载|最大浮力|所有整数解为|整数解为|解为|答案为)[\s:：为是]*"
)
_CN_QUANTITY_SUFFIX_RE = re.compile(r"[\s]*(?:物资|元|本|个|溶液|水|左右)$")
_POLARITY_CONFLICT_GROUPS: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (re.compile(r"(?:不能|不可以|无法|不成立|不存在|无解|错误|false|fail)", re.I), re.compile(r"(?:(?<!不)能够|(?<!不)能(?!量)|(?<!不)可以|(?<!不)成立|(?<!不)存在)", re.I)),
    (re.compile(r"(?:变大|增大|升高|上升|增加|偏大|大于)"), re.compile(r"(?:变小|减小|降低|下降|减少|偏小|小于|不变)")),
    (re.compile(r"(?:变小|减小|降低|下降|减少|偏小|小于)"), re.compile(r"(?:变大|增大|升高|上升|增加|偏大|大于|不变)")),
    (re.compile(r"不变"), re.compile(r"(?:变大|增大|变小|减小|升高|降低|上升|下降)")),
)
_FALSIFICATION_RE = re.compile(r"(?:\bFALSE\b|\bFAIL(?:ED)?\b|不成立|命题错误|反例|≇|≠|!=|无解|不存在|舍去|不合题意|不符合题意)", re.I)


def _replace_unicode_sup(m: re.Match[str]) -> str:
    exp = m.group(0).translate(_UNICODE_SUP_TRANS)
    return f"^({exp})" if exp.startswith(("-", "+")) else f"^{exp}"


def _clean_latex_text(val: str) -> str:
    s = str(val or "").strip()
    s = s.replace("$", "")
    while True:
        updated = _LATEX_TEXT_CMD_RE.sub(r"\1", s)
        if updated == s:
            break
        s = updated
    s = _LATEX_SIZE_CMD_RE.sub("", s)
    s = s.translate(_UNICODE_SUB_TRANS)
    s = _UNICODE_SUP_RUN_RE.sub(_replace_unicode_sup, s)
    s = re.sub(r"\^(?:\{\\circ\}|\\circ)\s*C\b", "°C", s)
    s = re.sub(r"\^(?:\{\\circ\}|\\circ)", "°", s)
    s = s.replace("℃", "°C")
    s = s.replace(r"\%", "%")
    s = s.replace(r"\,", " ").replace(r"\;", " ").replace(r"\!", "").replace(r"\quad", " ").replace(r"\qquad", " ")
    s = s.replace(r"\le", "<=").replace(r"\leq", "<=").replace("≤", "<=")
    s = s.replace(r"\ge", ">=").replace(r"\geq", ">=").replace("≥", ">=")
    s = s.replace(r"\times", "*").replace(r"\cdot", "*").replace("×", "*")
    s = s.replace(r"\Omega", "Ω").replace(r"\angle", "∠")
    s = re.sub(r"\\(?:triangle|bigtriangleup)(?![A-Za-z])", "△", s)
    s = re.sub(r"\\cong(?![A-Za-z])", "≌", s)
    s = re.sub(r"\\parallel(?![A-Za-z])", "∥", s)
    s = re.sub(r"\\perp(?![A-Za-z])", "⊥", s)
    while True:
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\{([^{}]+)\}\s*([0-9A-Za-z])", r"(\1)/(\2)", updated)
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\s*([0-9A-Za-z])\{([^{}]+)\}", r"(\1)/(\2)", updated)
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\s*([0-9A-Za-z])\s*([0-9A-Za-z])", r"(\1)/(\2)", updated)
        if updated == s:
            break
        s = updated
    # Normalize LaTeX brace exponents such as 10^{-4} -> 10^(-4), m^{3} -> m^3
    s = re.sub(r"\^\{(-?\d+)\}", lambda m: f"^({m.group(1)})" if m.group(1).startswith("-") else f"^{m.group(1)}", s)
    # Normalize letter_digit subscripts such as A_1 / A_{1} -> A1, U_0 -> U0
    s = re.sub(r"\b([A-Za-z])_\{?(\d+)\}?\b", r"\1\2", s)
    return s.strip()


def _norm_unit(u: str) -> str:
    s = str(u or "").strip()
    s = s.replace("℃", "°C").replace("°c", "°C")
    if s in ("元", "yuan", "YUAN"):
        return "元"
    if s in ("Ω", "ω", "欧"):
        return "ω"
    if s in ("°C", "°c"):
        return "°c"
    if s in ("°", "度"):
        return "°"
    return s.lower()


def _strip_var_prefix(val: str) -> str:
    s = _clean_latex_text(val)
    s = _VAR_PREFIX_RE.sub("", s).strip()
    s = normalize_math(s)
    # Strip trailing domain constraint like (0<=x<=40) when comparing formulas like y=-2x+240
    s = re.sub(r"\([^()]*[<>]=?[^()]*\)$", "", s).strip()
    # Expand scientific notation e.g. 2e7 -> 2*10**7, 8e-4 -> 8*10**(-4)
    s = _SCI_NOTATION_RE.sub(r"(\1*10**(\2))", s)
    # Strip any remaining short variable assignment such as x=, y=, AD=, CF=, BE=, x1=
    s = _VAR_PREFIX_RE.sub("", s).strip()
    return s.strip()


def _extract_unit_and_value(val: str) -> tuple[str, str]:
    s = _clean_latex_text(val)
    s = _VAR_PREFIX_RE.sub("", s).strip()
    s = re.sub(r"\s+", "", s)
    m = _TRAILING_UNIT_RE.match(s)
    if m and m.group(1) and re.search(r"\d", m.group(1)):
        unit = s[len(m.group(1)):]
        return m.group(1), unit
    return s, ""


def _parse_numeric_rational(val: str):
    """Parse a pure numeric/scientific/fraction expression into a sympy Rational, or None."""
    import sympy as sp

    s = _strip_var_prefix(val)
    if not s or re.search(r"[A-Za-z]", s):
        return None
    try:
        x = sp.Symbol("x", real=True)
        e, _ = expression(s, x)
        v = sp.simplify(e.doit())
        if v.is_number and v.is_real:
            return sp.nsimplify(v, rational=True)
    except Exception:
        pass
    # Fallback for large exponents like 10**9 or 10**(-9)
    try:
        m_sci = re.fullmatch(r"\(?([+-]?\d+(?:\.\d+)?)\*10\*\*\(([+-]?\d+)\)\)?", s)
        if m_sci:
            mant = sp.Rational(m_sci.group(1))
            exp = int(m_sci.group(2))
            if abs(exp) <= 30:
                return mant * (sp.Integer(10) ** exp)
    except Exception:
        pass
    return None


def _unit_scaled_equivalent(va: str, ua: str, vb: str, ub: str) -> bool:
    na = _norm_unit(ua)
    nb = _norm_unit(ub)
    if na not in _UNIT_SCALES_TO_BASE or nb not in _UNIT_SCALES_TO_BASE:
        return False
    dim_a, scale_a = _UNIT_SCALES_TO_BASE[na]
    dim_b, scale_b = _UNIT_SCALES_TO_BASE[nb]
    if dim_a != dim_b:
        return False
    ra = _parse_numeric_rational(va)
    rb = _parse_numeric_rational(vb)
    if ra is None or rb is None:
        return False
    import sympy as sp

    return sp.simplify(ra * sp.Rational(str(scale_a)) - rb * sp.Rational(str(scale_b))) == 0


def _strip_equivalent_paren_note(val: str) -> str:
    """Strip trailing parenthetical equivalent note like '24/5 (4.8)', '4.8（或 24/5）', or '0.08 m (8 cm)'.
    Only strips when the parenthetical value is mathematically/unit-equivalent to the main value.
    """
    s = _clean_latex_text(val)
    m = re.match(r"^(.*?)\s*[（(]\s*(?:或\s*)?([^()（）]+?)\s*[)）]\s*$", s)
    if not m:
        return s
    main_part = m.group(1).strip()
    alt_part = m.group(2).strip()
    if not main_part or not alt_part:
        return s
    # Avoid stripping coordinate pairs like "(2, 4)" or "A(8, 0)"
    if re.search(r"[,，]", alt_part):
        return s
    if _math_values_equivalent(main_part, alt_part, _allow_paren_strip=False):
        return main_part
    return s


def _strip_cn_quantity_wrappers(val: str) -> str:
    """Strip short Chinese label wrappers around a single numeric/unit quantity (e.g. '最大浮力 4000 N' -> '4000 N')."""
    s = _clean_latex_text(val)
    if not s or not re.search(r"[\u4e00-\u9fff]", s):
        return s
    if _FALSIFICATION_RE.search(s) or re.search(r"(?:大于|小于|偏大|偏小|变大|变小|不变|不能)", s):
        return s
    prev = None
    cur = s
    while cur != prev:
        prev = cur
        cur = _CN_QUANTITY_PREFIX_RE.sub("", cur).strip()
        cur = _CN_QUANTITY_SUFFIX_RE.sub("", cur).strip()
    # Also strip short leading Chinese noun phrase before a numeric value (e.g. "深度 0.08 m", "电压表示数 8 V")
    m_short = re.match(r"^[\u4e00-\u9fff]{1,8}[\s:：为是]*([+-]?\d.*)$", cur)
    if m_short:
        cand = m_short.group(1).strip()
        # Ensure candidate itself has no remaining Chinese words (other than trailing unit)
        cand_val, _ = _extract_unit_and_value(_strip_equivalent_paren_note(cand))
        if not re.search(r"[\u4e00-\u9fff]", cand_val):
            cur = cand
    return cur


def _math_values_equivalent(a: str, b: str, *, _allow_paren_strip: bool = True) -> bool:
    import sympy as sp

    if _allow_paren_strip:
        a = _strip_equivalent_paren_note(a)
        b = _strip_equivalent_paren_note(b)

    ca_text = _clean_latex_text(a)
    cb_text = _clean_latex_text(b)

    # Coordinate pair equivalence e.g. P(2, 4) vs (2, 4), A_1(2,-1) vs A1(2,-1), (7/4, 0) vs (1.75, 0)
    ca = _COORD_PAIR_RE.match(ca_text)
    cb = _COORD_PAIR_RE.match(cb_text)
    if ca and cb:
        return _math_values_equivalent(ca.group(1), cb.group(1)) and _math_values_equivalent(
            ca.group(2), cb.group(2)
        )

    # Handle physical/currency units (both two-sided matching/scaled units and single-sided unit on fill blanks)
    a_work = _strip_cn_quantity_wrappers(a)
    b_work = _strip_cn_quantity_wrappers(b)
    if _allow_paren_strip:
        a_work = _strip_equivalent_paren_note(a_work)
        b_work = _strip_equivalent_paren_note(b_work)

    va, ua = _extract_unit_and_value(a_work)
    vb, ub = _extract_unit_and_value(b_work)
    if ua and ub:
        if _norm_unit(ua) == _norm_unit(ub):
            a_work, b_work = va, vb
        elif _unit_scaled_equivalent(va, ua, vb, ub):
            return True
        else:
            return False
    elif ua and not ub and _norm_unit(ua) != "%":
        a_work = va
    elif ub and not ua and _norm_unit(ub) != "%":
        b_work = vb

    na = _strip_var_prefix(a_work)
    nb = _strip_var_prefix(b_work)
    if not na or not nb:
        return False
    if na.lower() == nb.lower():
        return True
    try:
        x = sp.Symbol("x", real=True)
        sym_map = {
            name: sp.Symbol(name, real=True)
            for name in ("y", "z", "a", "b", "c", "d", "k", "m", "n", "t", "p", "q", "r", "v", "I", "R", "U")
        }
        ea, _ = expression(na, x, symbols=sym_map)
        eb, _ = expression(nb, x, symbols=sym_map)
        diff = sp.simplify(ea.doit() - eb.doit())
        return diff == 0
    except Exception:
        ra = _parse_numeric_rational(na)
        rb = _parse_numeric_rational(nb)
        if ra is not None and rb is not None:
            return sp.simplify(ra - rb) == 0
        return False


def _normalize_plain_answer(text: str) -> str:
    s = _clean_latex_text(text).lower()
    s = re.sub(r"[\s。，,；;：:、.．!?？！'\"`“”‘’()（）\[\]]+", "", s)
    return s


def _split_outside_parens(text: str, *, include_comma: bool = True, include_or: bool = True) -> list[str]:
    """Split text on separators outside (), （）, and [] so coordinates like (2, -1) and LaTeX \\, / \\; stay intact."""
    s = _clean_latex_text(text)
    if not s:
        return []
    seps = {"、", ";", "；", "|", "｜", "\n"}
    if include_comma:
        seps.update({",", "，"})
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in "（([":
            depth += 1
            buf.append(ch)
        elif ch in "）)]":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch in seps:
            token = "".join(buf).strip()
            if token:
                parts.append(token)
            buf = []
        elif depth == 0 and include_or and ch == "或":
            token = "".join(buf).strip()
            if token:
                parts.append(token)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _strip_cn_answer_lead(val: str) -> str:
    """Strip harmless descriptive Chinese lead phrases before formulas/inequalities/coordinates.
    Never strips when negation or falsification markers are present.
    """
    s = _clean_latex_text(val)
    if not s or not re.search(r"[\u4e00-\u9fff]", s):
        return s
    if _FALSIFICATION_RE.search(s) or re.search(r"(?:不存在|无解|没有|不能)", s):
        return s
    prev = None
    cur = s
    while cur != prev:
        prev = cur
        cur = re.sub(r"^存在\s*[，,：:；;\s]*", "", cur).strip()
        cur = _CN_ANSWER_LEAD_RE.sub("", cur).strip()
    return cur


def _strip_explanatory_paren_remark(val: str) -> str:
    """Strip non-contradictory trailing Chinese explanatory notes like '（其中(6, 0)与点C重合）'.
    Never strips remarks containing rejection/contradiction markers such as '舍去'/'不合题意'.
    """
    s = _clean_latex_text(val)
    m = _EXPLANATORY_PAREN_REMARK_RE.search(s)
    if not m:
        return s
    remark = m.group(0)
    if _EXPLANATORY_REJECT_RE.search(remark):
        return s
    trimmed = s[: m.start()].strip()
    return trimmed if trimmed else s


def _strip_one_sided_domain_note(ev: str, sv: str) -> tuple[str, str]:
    """Strip a parenthetical domain annotation attached to a formula (e.g. 'w=2x+300（20≤x≤30，x为整数）')
    only when present on one side and absent on the other, so domain contradictions are never hidden.
    """
    e = _clean_latex_text(ev)
    s = _clean_latex_text(sv)
    has_e_ineq = bool(re.search(r"[<>]=?", e))
    has_s_ineq = bool(re.search(r"[<>]=?", s))
    if has_s_ineq and not has_e_ineq and "=" in s and _ONE_SIDED_DOMAIN_NOTE_RE.search(s):
        s = _ONE_SIDED_DOMAIN_NOTE_RE.sub("", s).strip()
    elif has_e_ineq and not has_s_ineq and "=" in e and _ONE_SIDED_DOMAIN_NOTE_RE.search(e):
        e = _ONE_SIDED_DOMAIN_NOTE_RE.sub("", e).strip()
    return e, s


def _strip_subpart_lead_markers(exp: str, blind: str) -> tuple[str, str]:
    """Strip harmless leading list/existence/descriptive markers when neither side negates."""
    e = _strip_explanatory_paren_remark(exp)
    b = _strip_explanatory_paren_remark(blind)
    e, b = _strip_one_sided_domain_note(e, b)
    has_neg = bool(
        re.search(r"(?:不存在|无解|没有|不能)", e)
        or re.search(r"(?:不存在|无解|没有|不能)", b)
    )
    if not has_neg:
        e = _strip_cn_answer_lead(e)
        b = _strip_cn_answer_lead(b)
    # Strip leading point/set label like "C: ..." or "M: ..." or "M 的坐标为 ..."
    e = re.sub(r"^(?:[A-Za-z](?:_?\d)?\s*(?:[:：]|的坐标为)\s*)", "", e).strip()
    b = re.sub(r"^(?:[A-Za-z](?:_?\d)?\s*(?:[:：]|的坐标为)\s*)", "", b).strip()
    # Strip leading integer-solution list wrappers like "integers: [1, 2]" vs "所有整数解为 1, 2"
    m_e_int = re.match(r"^(?:所有)?整数解(?:为|有|是)?\s*[:：]?\s*(.+)$", e)
    m_b_int = re.match(r"^(?:integers?|integer\s+solutions?)\s*[:：=]?\s*\[([^\[\]]+)\]$", b, re.I)
    if m_e_int and m_b_int:
        e = m_e_int.group(1).strip()
        b = m_b_int.group(1).strip()
    return e, b


def _split_numbered_subpart_answers(text: str) -> list[tuple[int, str]]:
    """Split '(1) ...；(2) ...' or 'PROVED: (1) ...; (2) ...' into ordered [(1, ...), (2, ...)] pairs."""
    s = _SCRIPT_STATUS_LEAD_RE.sub("", str(text or "").strip()).strip()
    matches = list(_SUBPART_ANS_SPLIT_RE.finditer(s))
    if len(matches) < 2:
        return []
    ordered: list[re.Match[str]] = []
    expected_num = 1
    for m in matches:
        num = int(m.group(1))
        if not ordered:
            if num == 1:
                ordered.append(m)
                expected_num = 2
        elif num == expected_num:
            ordered.append(m)
            expected_num += 1
    if len(ordered) < 2:
        ordered = matches
    out: list[tuple[int, str]] = []
    for idx, m in enumerate(ordered):
        num = int(m.group(1))
        start = m.end()
        end = ordered[idx + 1].start() if idx + 1 < len(ordered) else len(s)
        body = s[start:end].strip().strip("；;。.")
        out.append((num, body))
    return out


def _pair_answer_subparts(exp_text: str, other_text: str) -> tuple[list[tuple[int | None, str, str]] | None, str]:
    """Align numbered subparts (1)(2)(3) or semicolon/newline clauses between two answers."""
    exp_subs = _split_numbered_subpart_answers(exp_text)
    other_subs = _split_numbered_subpart_answers(other_text)
    if exp_subs and other_subs:
        if len(exp_subs) != len(other_subs) or [n for n, _ in exp_subs] != [n for n, _ in other_subs]:
            return None, "小问编号或数量不一致"
        return [(n, ev, sv) for (n, ev), (_, sv) in zip(exp_subs, other_subs)], ""
    exp_clauses = _split_outside_parens(exp_text, include_comma=False, include_or=False)
    other_clauses = _split_outside_parens(other_text, include_comma=False, include_or=False)
    if len(exp_clauses) > 1 and len(exp_clauses) == len(other_clauses):
        return [(idx, ev, sv) for idx, (ev, sv) in enumerate(zip(exp_clauses, other_clauses), 1)], ""
    return [(None, exp_text, other_text)], ""


def _is_proof_placeholder_answer(text: str) -> bool:
    """Return True when the reference answer is a proof/derivation placeholder (e.g. '见解析' or '见解析（...）')."""
    s = _clean_latex_text(text).strip()
    if not s:
        return False
    return bool(_PROOF_PLACEHOLDER_RE.match(s))


def _unordered_items_match(
    exp_items: list[str],
    blind_items: list[str],
    *,
    allow_plain: bool = True,
) -> bool:
    """Exact 1-to-1 unordered set comparator for coordinate/value lists."""
    if len(exp_items) <= 1 or len(exp_items) != len(blind_items):
        return False
    unmatched = list(blind_items)
    for ei in exp_items:
        found_idx = None
        for i, bi in enumerate(unmatched):
            ei_s, bi_s = _strip_subpart_lead_markers(ei, bi)
            if (
                (allow_plain and _normalize_plain_answer(ei_s) == _normalize_plain_answer(bi_s))
                or _math_values_equivalent(ei_s, bi_s)
            ):
                found_idx = i
                break
        if found_idx is None:
            return False
        unmatched.pop(found_idx)
    return True


def _single_part_match(exp: str, blind: str) -> bool:
    exp_s, blind_s = _strip_subpart_lead_markers(exp, blind)
    if _normalize_plain_answer(exp_s) == _normalize_plain_answer(blind_s):
        return True
    if _math_values_equivalent(exp_s, blind_s):
        return True
    # Multi-item within a single subpart (e.g. "A1(2,-1), B1(5,1), C1(6,-3)" or "C(18,0) 或 C(7/4,0)")
    exp_items = _split_outside_parens(exp_s, include_comma=True, include_or=True)
    blind_items = _split_outside_parens(blind_s, include_comma=True, include_or=True)
    return _unordered_items_match(exp_items, blind_items, allow_plain=True)


def _answers_match(
    expected_list: list[str],
    blind_raw: str,
    *,
    is_choice: bool,
    options: list[tuple[str, str]],
) -> bool:
    blind = str(blind_raw or "").strip()
    if not expected_list or not blind:
        return False

    if is_choice:
        exp_letters = "".join(
            re.sub(r"[\s.．、,，;；]+", "", str(a).strip().upper())
            for a in expected_list
        )
        # Extract leading choice letter if blind solver wrote "B. 10:00" or "选B"
        b_up = blind.upper().strip()
        m_lead = re.match(r"^(?:选|答案[:：]?)?\s*([A-D]{1,4})(?:\s*[.．、:：)\]]|\s|$)", b_up)
        b_letters = m_lead.group(1) if m_lead else re.sub(r"[\s.．、,，;；]+", "", b_up)
        if b_letters == exp_letters:
            return True
        # Also allow matching the exact option text of the single expected choice
        if len(exp_letters) == 1:
            opt_map = {k: t for k, t in options}
            exp_opt_text = opt_map.get(exp_letters, "")
            if exp_opt_text and (
                _normalize_plain_answer(exp_opt_text) == _normalize_plain_answer(blind)
                or _math_values_equivalent(exp_opt_text, blind)
            ):
                return True
        return False

    # Multi-blank pipe-separated or list-based expected answers
    if len(expected_list) > 1 or any("|" in a for a in expected_list):
        exp_parts: list[str] = []
        for a in expected_list:
            exp_parts.extend(p.strip() for p in str(a).split("|") if p.strip())
        blind_parts = [p.strip() for p in re.split(r"[|｜;；\n]+", blind) if p.strip()]
        if len(exp_parts) == len(blind_parts) and exp_parts:
            return all(_single_part_match(ep, bp) for ep, bp in zip(exp_parts, blind_parts))

    # Single expected answer (or numbered subparts "(1)...；(2)...")
    exp_joined = " ".join(str(a).strip() for a in expected_list if str(a).strip())
    exp_subs = _split_numbered_subpart_answers(exp_joined)
    blind_subs = _split_numbered_subpart_answers(blind)
    if exp_subs and blind_subs and len(exp_subs) == len(blind_subs):
        if all(
            en == bn and _single_part_match(ev, bv)
            for (en, ev), (bn, bv) in zip(exp_subs, blind_subs)
        ):
            return True

    if _single_part_match(exp_joined, blind):
        return True
    # Clause-by-clause split by semicolon / newline (e.g. "1 <= x < 3; integers: [1, 2]")
    exp_clauses = _split_outside_parens(exp_joined, include_comma=False, include_or=False)
    blind_clauses = _split_outside_parens(blind, include_comma=False, include_or=False)
    if len(exp_clauses) > 1 and len(exp_clauses) == len(blind_clauses):
        if all(_single_part_match(ec, bc) for ec, bc in zip(exp_clauses, blind_clauses)):
            return True
    # Multi-root equation sets like "x1=1, x2=-2" vs "-2或1"
    exp_roots = _split_outside_parens(exp_joined, include_comma=True, include_or=True)
    blind_roots = _split_outside_parens(blind, include_comma=True, include_or=True)
    if _unordered_items_match(exp_roots, blind_roots, allow_plain=False):
        return True
    return False


_QUALITATIVE_SCRIPT_STATUSES = frozenset({"QUALITATIVE", "NEEDS_HUMAN"})
_ALGEBRAIC_INEQ_RE = re.compile(r"(?:[<>]=?|[A-Za-z]\s*=\s*[^,，;；]*[A-Za-z])")
_NUM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])("
    r"[+-]?\d+(?:\.\d+)?[eE][+-]?\d+"
    r"|[+-]?\d+(?:\.\d+)?\s*\*\s*10\^\(?[+-]?\d+\)?"
    r"|\([+-]?\d+\)/\([+-]?\d+\)"
    r"|[+-]?\d+/\d+"
    r"|[+-]?\d+(?:\.\d+)?%"
    r"|[+-]?\d+(?:\.\d+)?"
    r")(?![0-9._])"
)


def _extract_numeric_tokens(text: str) -> list[tuple[Any, bool]]:
    """Extract exact (sympy.Rational, is_percent) values from prose/summary while ignoring subpart labels, var subscripts & unit powers."""
    s = _clean_latex_text(text)
    # Remove leading subpart labels like "(1) " / "(2) "
    s = _SUBPART_ANS_SPLIT_RE.sub(" ", s)
    # Remove symbolic inverse proportionality like "∝ 1/R"
    s = re.sub(r"∝\s*1/[A-Za-z][A-Za-z0-9_]*", " ", s)
    # Remove unit exponents like m^3, cm^2, s^2
    s = re.sub(r"(?<=[A-Za-z])\^\(?-?\d+\)?", "", s)
    # Remove identifier-attached subscripts like A1, U0, R2, H2O (not scientific notation like 2e7)
    s = re.sub(r"\b([A-Za-z]{1,4})_?(\d+)\b", lambda m: m.group(0) if re.fullmatch(r"\d+[eE]\d+", m.group(0)) else m.group(1), s)

    tokens: list[tuple[Any, bool]] = []
    for m in _NUM_TOKEN_RE.finditer(s):
        raw = m.group(1).strip()
        is_pct = raw.endswith("%")
        val_str = raw[:-1] if is_pct else raw
        r = _parse_numeric_rational(val_str)
        if r is not None:
            tokens.append((r, is_pct))
    return tokens


def _has_polarity_conflict(ev: str, sv: str) -> bool:
    for pat_a, pat_b in _POLARITY_CONFLICT_GROUPS:
        if (pat_a.search(sv) and pat_b.search(ev) and not pat_a.search(ev)) or (
            pat_a.search(ev) and pat_b.search(sv) and not pat_a.search(sv)
        ):
            return True
    return False


def _is_pure_math_or_formula_clause(text: str) -> bool:
    """Return True if text is a pure numeric/algebraic/coordinate answer without prose words."""
    s = _clean_latex_text(text)
    if not s:
        return False
    if re.search(r"[\u4e00-\u9fff]", s):
        return False
    # If it contains >=2-letter English prose words (other than known units/short var labels), treat as summary prose
    words = re.findall(r"[A-Za-z]{2,}", s)
    known = {"cm", "mm", "km", "kg", "mg", "ml", "pa", "kpa", "min", "mmhg", "area", "ad", "be", "cf", "ab", "ac", "bc", "ef", "op", "sin", "cos", "tan", "sqrt", "abs"}
    prose_words = [w for w in words if w.lower() not in known]
    return len(prose_words) == 0


def _reconcile_verified_script_summary(
    expected_answers: list[str],
    s_ans: str,
    blind_answer: str,
    *,
    is_choice: bool,
) -> tuple[str | None, str]:
    """Deterministic anti-cheat check for VERIFIED (assertions_passed=True) script summaries containing
    English/proof/prose descriptions.
    Returns (status, note):
      - (None, reason) when any numeric/algebraic/polarity/falsification conflict exists -> caller MUST force MISMATCH (P0).
      - ("MATCH", note) when all quantitative items agree 100% and non-exact clauses are matched by blind_answer or exact numeric multisets.
      - ("NEEDS_HUMAN", note) when zero numeric/polarity conflict exists but proof/qualitative prose needs human spot-check (P1).
    """
    if is_choice or not expected_answers or not s_ans:
        return None, ""
    exp_joined = " | ".join(expected_answers)

    # 1. Hard guard against any falsification/refutation marker in computed_answer
    if _FALSIFICATION_RE.search(s_ans) and not _FALSIFICATION_RE.search(exp_joined):
        return None, "脚本输出含否定/反例结论"

    # 2. Multi-blank pipe-separated fill questions must match blank-for-blank; never soften numeric mismatch
    if len(expected_answers) > 1 or any("|" in a for a in expected_answers):
        return None, "多空客观题存在空位不一致"

    # 3. Pair up subparts (1)...(2)... if present; otherwise compare whole/semicolon clauses
    pairs, pair_err = _pair_answer_subparts(exp_joined, s_ans)
    if pairs is None:
        return None, pair_err
    blind_subs = dict(_split_numbered_subpart_answers(blind_answer)) if blind_answer else {}

    needs_human_clauses = 0
    matched_summary_clauses = 0

    for sub_no, ev, sv in pairs:
        if _single_part_match(ev, sv):
            continue

        # Reject falsification or polarity contradiction on this subpart
        if _FALSIFICATION_RE.search(sv) and not _FALSIFICATION_RE.search(ev):
            return None, f"第({sub_no})问存在否定结论冲突" if sub_no else "存在否定结论冲突"
        if _has_polarity_conflict(ev, sv):
            return None, f"第({sub_no})问存在方向/结论极性矛盾" if sub_no else "存在方向/结论极性矛盾"

        # Proof placeholder (e.g. "见解析") with verified script (assertions_passed=True, no falsification)
        # routes to P1 NEEDS_HUMAN rather than silent MATCH or false numeric mismatch.
        if _is_proof_placeholder_answer(ev):
            needs_human_clauses += 1
            continue

        # If both sides are pure numeric/algebraic formulas (no prose summary), failure of _single_part_match is a HARD contradiction!
        ev_lead, sv_lead = _strip_subpart_lead_markers(ev, sv)
        if _is_pure_math_or_formula_clause(ev_lead) and _is_pure_math_or_formula_clause(sv_lead):
            return None, "数值或代数表达式实算不一致"
        # Algebraic equation/inequality on a single-item non-prose clause must match algebraically
        is_proof_prose = bool(
            re.search(r"(?:由\s*[（(]?\d+[）)]?\s*得|因为|所以|故|因此|综上|求证|证明|全等|相似)", ev_lead)
            or (_SCRIPT_STATUS_LEAD_RE.match(s_ans) and not _extract_numeric_tokens(sv_lead))
        )
        if (
            _ALGEBRAIC_INEQ_RE.search(ev_lead)
            and _ALGEBRAIC_INEQ_RE.search(sv_lead)
            and len(re.findall(r"[\u4e00-\u9fff]", ev_lead)) < 3
            and not is_proof_prose
        ):
            return None, "方程或不等式实算不一致"

        # If both sides carry inequality operators, verify inequality directions match (prevents x>=20 vs x<=20 bypass)
        ev_ineqs = re.findall(r"<=|>=|<|>", ev_lead)
        sv_ineqs = re.findall(r"<=|>=|<|>", sv_lead)
        if ev_ineqs and sv_ineqs and sorted(ev_ineqs) != sorted(sv_ineqs):
            return None, f"第({sub_no})问不等号方向不一致" if sub_no else "不等号方向不一致"

        # Strict numeric-value consistency: EVERY numeric value in script computed_answer MUST appear in expected!
        sv_nums = _extract_numeric_tokens(sv_lead)
        ev_nums = _extract_numeric_tokens(ev_lead)
        if sv_nums:
            if not ev_nums:
                return None, "脚本含实算数值但参考答案无对应数值"
            ev_set = set(ev_nums)
            for num_tok in sv_nums:
                if num_tok not in ev_set:
                    return None, f"脚本数值 {num_tok[0]} 与参考答案不一致"
            # Also check reverse when sv is a quantitative summary with all answers listed (avoid missing key wrong number in ev)
            sv_set = set(sv_nums)
            if sv_set == ev_set:
                # Check if prose is purely quantitative summary (no proof/qualitative law)
                if not re.search(r"(?:proved|proof|increases|decreases|control|constant|∝|证明|见解析|反比|正比)", sv, re.I):
                    matched_summary_clauses += 1
                    continue

        # Check if blind_answer verbatim matches this subpart (only reached AFTER passing all numeric/polarity checks above!)
        b_sub = blind_subs.get(sub_no) if sub_no is not None else blind_answer
        if b_sub and _single_part_match(ev, b_sub) and not re.search(r"(?:proved|proof|证明|见解析)", ev + " " + sv, re.I):
            matched_summary_clauses += 1
            continue

        needs_human_clauses += 1

    if needs_human_clauses == 0 and matched_summary_clauses > 0:
        return "MATCH", "脚本校验通过且全部关键数值与参考答案一致（已忽略英文/单位摘要格式差异）"
    if needs_human_clauses > 0:
        return "NEEDS_HUMAN", "脚本校验已通过且数值无冲突，含证明或定性表述差异建议人工抽检"
    return "MATCH", "脚本校验通过且答案一致"


def _is_human_only_question(item: dict[str, Any]) -> bool:
    q = item["question"]
    stem = str(q.get("stem") or "")
    qtype = str(q.get("qtype") or "").strip().lower()
    sec_type = item["section_type"]
    if qtype in ("writing", "essay", "proof") or sec_type == "writing":
        return True
    if _PROOF_RE.search(stem):
        return True
    exp_text = " ".join(str(a or "") for a in (q.get("answers") or []))
    if (qtype in _SUBJECTIVE_QTYPES or sec_type in _SUBJECTIVE_QTYPES) and len(exp_text) >= 45:
        return True
    return False


_SCRIPT_UNSOLVABLE_STATUSES = frozenset(
    {"UNSOLVABLE", "FALSE_PROPOSITION", "CONTRADICTION", "INVALID_PROBLEM"}
)
_SCRIPT_FAIL_STATUSES = frozenset({"MISMATCH", "FAILED", "ERROR"})
_SCRIPT_SIGNAL_KEYS = (
    "computed_answer",
    "assertions_passed",
    "counterexample_found",
    "script_status",
    "evidence",
    "checks",
)


def parse_script_output(raw: Any) -> Any:
    """Parse structured JSON from a script stdout string, dict, or list."""
    if raw is None or isinstance(raw, (dict, list)):
        return raw
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    # Strip optional markdown code fences
    fence_match = re.search(r"```(?:json)?\s*([\[{].*?[\]}])\s*```", s, re.DOTALL | re.IGNORECASE)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except Exception:
            pass
    try:
        return json.loads(s)
    except Exception:
        pass
    # Fallback: locate the last valid JSON object/array printed on stdout
    for start_ch, end_ch in (("[", "]"), ("{", "}")):
        r_end = s.rfind(end_ch)
        if r_end == -1:
            continue
        pos = s.find(start_ch)
        while pos != -1 and pos < r_end:
            try:
                return json.loads(s[pos : r_end + 1])
            except Exception:
                pos = s.find(start_ch, pos + 1)
    # NDJSON fallback: parse line-by-line JSON objects
    nd_items: list[dict[str, Any]] = []
    for ln in s.splitlines():
        ln = ln.strip()
        if ln.startswith("{") and ln.endswith("}"):
            try:
                obj = json.loads(ln)
                if isinstance(obj, dict):
                    nd_items.append(obj)
            except Exception:
                continue
    return nd_items if nd_items else None


def _coerce_computed_answer(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return " | ".join(str(v).strip() for v in val if str(v or "").strip())
    if isinstance(val, dict):
        return json.dumps(val, ensure_ascii=False)
    return str(val).strip()


def _normalize_script_record(raw: Any, *, allow_generic_answer: bool = False) -> dict[str, Any] | None:
    parsed = parse_script_output(raw)
    if isinstance(parsed, list):
        # Single-item list attached to one question entry
        if len(parsed) == 1 and isinstance(parsed[0], dict):
            parsed = parsed[0]
        else:
            return None
    if not isinstance(parsed, dict):
        return None
    has_signal = any(k in parsed for k in _SCRIPT_SIGNAL_KEYS) or (
        allow_generic_answer and ("answer" in parsed or "status" in parsed)
    )
    if not has_signal:
        return None
    computed_raw = parsed.get("computed_answer")
    if computed_raw is None and allow_generic_answer:
        computed_raw = parsed.get("answer")
    computed_answer = _coerce_computed_answer(computed_raw)
    assertions_passed = parsed.get("assertions_passed")
    if not isinstance(assertions_passed, bool):
        assertions_passed = None
    counterexample_raw = parsed.get("counterexample_found")
    counterexample_found = bool(counterexample_raw)
    counterexample_detail = (
        counterexample_raw
        if isinstance(counterexample_raw, (str, dict, list)) and counterexample_raw
        else None
    )
    script_status = str(
        parsed.get("script_status") or (parsed.get("status") if allow_generic_answer else "") or ""
    ).strip().upper()
    evidence_parts: list[str] = []
    for k in ("evidence", "details", "checks"):
        ev = parsed.get(k)
        if isinstance(ev, str) and ev.strip():
            evidence_parts.append(ev.strip())
        elif isinstance(ev, (dict, list)) and ev:
            evidence_parts.append(json.dumps(ev, ensure_ascii=False))
    if counterexample_detail is not None:
        detail_str = (
            counterexample_detail
            if isinstance(counterexample_detail, str)
            else json.dumps(counterexample_detail, ensure_ascii=False)
        )
        if detail_str not in " ".join(evidence_parts):
            evidence_parts.append(f"反例={detail_str}")
    return {
        "computed_answer": computed_answer,
        "assertions_passed": assertions_passed,
        "counterexample_found": counterexample_found,
        "script_status": script_status,
        "unsolvable": bool(parsed.get("unsolvable")),
        "evidence": "；".join(evidence_parts),
    }


def _index_blind_results(
    blind_results: list[dict[str, Any]] | dict[Any, Any] | str,
) -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]]]:
    if isinstance(blind_results, str):
        parsed = parse_script_output(blind_results)
        blind_results = parsed if isinstance(parsed, (list, dict)) else []
    if isinstance(blind_results, dict):
        for container_key in ("results", "items", "questions"):
            if isinstance(blind_results.get(container_key), list):
                blind_results = blind_results[container_key]
                break
    by_no: dict[int, dict[str, Any]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    if isinstance(blind_results, dict):
        if "question_no" in blind_results or "question_id" in blind_results:
            blind_results = [blind_results]
        else:
            for k, v in blind_results.items():
                entry = v if isinstance(v, dict) else {"answer": str(v)}
                if isinstance(k, int) and not isinstance(k, bool):
                    by_no[k] = entry
                elif isinstance(k, str):
                    if k.strip().isdigit():
                        by_no[int(k.strip())] = entry
                    by_id[k.strip()] = entry
            return by_no, by_id
    if isinstance(blind_results, list):
        for idx, entry in enumerate(blind_results, 1):
            if not isinstance(entry, dict):
                by_no[idx] = {"answer": str(entry)}
                continue
            q_no = entry.get("question_no")
            if isinstance(q_no, int) and not isinstance(q_no, bool):
                by_no[q_no] = entry
            elif isinstance(q_no, str) and q_no.strip().isdigit():
                by_no[int(q_no.strip())] = entry
            qid = entry.get("question_id")
            if isinstance(qid, str) and qid.strip():
                by_id[qid.strip()] = entry
    return by_no, by_id


def _extract_entry_script_verification(
    entry: dict[str, Any] | None,
    external_entry: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if external_entry is not None:
        rec = _normalize_script_record(external_entry, allow_generic_answer=True)
        if rec is not None:
            return rec
    if not isinstance(entry, dict):
        return None
    for key in ("script_verification", "script_output", "script_result", "stdout"):
        if key in entry and entry[key] is not None:
            rec = _normalize_script_record(entry[key], allow_generic_answer=True)
            if rec is not None:
                return rec
    return _normalize_script_record(entry, allow_generic_answer=False)


def compare_blind_solve_results(
    paper_doc: dict[str, Any],
    blind_results: list[dict[str, Any]] | dict[Any, Any] | str,
    *,
    script_results: list[dict[str, Any]] | dict[Any, Any] | str | None = None,
) -> dict[str, Any]:
    """Compare gold answers in paper_doc against independent blind-solve outputs.
    Enforces direct pass-through of structured Python/SymPy script outputs so LLM free text
    or self-reported status can never override a script failure, counterexample, or contradiction.
    Classifies every question into: MATCH | MISMATCH | UNSOLVABLE | NEEDS_HUMAN.
    """
    by_no, by_id = _index_blind_results(blind_results)
    script_by_no: dict[int, dict[str, Any]] = {}
    script_by_id: dict[str, dict[str, Any]] = {}
    if script_results is not None:
        script_by_no, script_by_id = _index_blind_results(script_results)
    counts = {"MATCH": 0, "MISMATCH": 0, "UNSOLVABLE": 0, "NEEDS_HUMAN": 0}
    out_items: list[dict[str, Any]] = []

    for item in _iter_questions(paper_doc):
        q = item["question"]
        q_no = item["question_no"]
        seq_no = item["seq_no"]
        qid = item["question_id"]
        sec_type = item["section_type"]
        is_choice = _is_choice_question(q, sec_type)
        norm_opts = [_normalize_option_item(o, idx) for idx, o in enumerate(q.get("options") or [])]
        expected_answers = [str(a or "").strip() for a in (q.get("answers") or []) if str(a or "").strip()]
        expected_joined = " | ".join(expected_answers)

        entry = by_id.get(qid) or by_no.get(q_no) or by_no.get(seq_no)
        ext_script = script_by_id.get(qid) or script_by_no.get(q_no) or script_by_no.get(seq_no)
        script_ver = _extract_entry_script_verification(entry, ext_script)

        blind_answer = str((entry or {}).get("answer") or "").strip()
        if not blind_answer and script_ver and script_ver["computed_answer"]:
            blind_answer = script_ver["computed_answer"]
        blind_status_hint = str((entry or {}).get("status") or "").strip().upper()
        blind_reason = str((entry or {}).get("reasoning") or (entry or {}).get("reason") or "").strip()

        status: str
        reason: str
        script_override = False

        # 0. Machine-enforced code calculation direct pass-through (NEVER overridable by LLM text/status)
        if script_ver is not None:
            s_passed = script_ver["assertions_passed"]
            s_counter = script_ver["counterexample_found"]
            s_status = script_ver["script_status"]
            s_ans = script_ver["computed_answer"]
            s_ev = script_ver["evidence"]
            ev_suffix = f"；脚本证据：{s_ev}" if s_ev else ""

            if (
                s_passed is False
                or s_counter
                or s_status in _SCRIPT_UNSOLVABLE_STATUSES
                or s_status in _SCRIPT_FAIL_STATUSES
                or script_ver["unsolvable"]
            ):
                script_override = True
                if (
                    s_status in _SCRIPT_UNSOLVABLE_STATUSES
                    or script_ver["unsolvable"]
                    or blind_status_hint == "UNSOLVABLE"
                ):
                    status = "UNSOLVABLE"
                else:
                    status = "MISMATCH"
                flags: list[str] = []
                if s_passed is False:
                    flags.append("assertions_passed=False")
                if s_counter:
                    flags.append("counterexample_found=True")
                if s_status in _SCRIPT_UNSOLVABLE_STATUSES or s_status in _SCRIPT_FAIL_STATUSES:
                    flags.append(f"script_status={s_status}")
                ans_note = f"；脚本实算={s_ans}" if s_ans else ""
                reason = (
                    f"【代码实算强制拦截】{', '.join(flags) or '脚本校验失败'}"
                    f"{ans_note}（参考答案={expected_joined}）{ev_suffix}"
                )
            elif s_ans:
                if _answers_match(expected_answers, s_ans, is_choice=is_choice, options=norm_opts):
                    status = "MATCH"
                    reason = f"脚本实算答案与标准答案一致（实算={s_ans}）{ev_suffix}。"
                elif s_status in _QUALITATIVE_SCRIPT_STATUSES and not is_choice:
                    # Qualitative / NEEDS_HUMAN script result (assertions_passed is not False & no counterexample)
                    status = "NEEDS_HUMAN"
                    reason = (
                        f"定性/开放题建议人工抽检（script_status={s_status}；"
                        f"脚本摘要=「{s_ans}」，参考答案=「{expected_joined}」）{ev_suffix}"
                    )
                elif s_status == "VERIFIED" and s_passed is True and not is_choice:
                    rec_status, rec_note = _reconcile_verified_script_summary(
                        expected_answers,
                        s_ans,
                        blind_answer,
                        is_choice=is_choice,
                    )
                    if rec_status == "MATCH":
                        status = "MATCH"
                        reason = f"{rec_note}（实算={s_ans}）{ev_suffix}。"
                    elif rec_status == "NEEDS_HUMAN":
                        status = "NEEDS_HUMAN"
                        reason = (
                            f"{rec_note}（脚本摘要=「{s_ans}」，参考答案=「{expected_joined}」）{ev_suffix}"
                        )
                    else:
                        script_override = True
                        status = "MISMATCH"
                        conflict_prefix = f"（{rec_note}）" if rec_note else ""
                        reason = (
                            f"【代码实算强制拦截】脚本实算答案「{s_ans}」与参考答案「{expected_joined}」矛盾"
                            f"{conflict_prefix}（禁止由自由文本覆写）{ev_suffix}"
                        )
                else:
                    script_override = True
                    status = "MISMATCH"
                    reason = (
                        f"【代码实算强制拦截】脚本实算答案「{s_ans}」与参考答案「{expected_joined}」矛盾"
                        f"（禁止由自由文本覆写）{ev_suffix}"
                    )
            else:
                # Script metadata present without failure or computed_answer -> fall through to standard check
                script_ver_handled = False
                if not script_ver_handled:
                    status = ""
                    reason = ""
        else:
            status = ""
            reason = ""

        if not status:
            # 1. Explicit UNSOLVABLE signal (from blind solver or missing required diagram)
            is_unsolvable_flag = (
                blind_status_hint == "UNSOLVABLE"
                or bool((entry or {}).get("unsolvable"))
                or (
                    bool(_UNSOLVABLE_HINT_RE.search(blind_answer))
                    and not _UNSOLVABLE_HINT_RE.search(expected_joined)
                )
            )
            if is_unsolvable_flag:
                status = "UNSOLVABLE"
                reason = blind_reason or f"盲解判定本题不可解/条件不足（盲解输出：{blind_answer or 'UNSOLVABLE'}）。"
            elif blind_status_hint == "NEEDS_HUMAN" or bool((entry or {}).get("needs_human")):
                status = "NEEDS_HUMAN"
                reason = blind_reason or "盲解模型标记本题需人工复核。"
            elif not entry or not blind_answer:
                if _is_human_only_question(item):
                    status = "NEEDS_HUMAN"
                    reason = "开放/证明/主观大题未提供可比对客观答项，转入人工复核。"
                else:
                    status = "NEEDS_HUMAN"
                    reason = "未提供该题盲解结果，需人工核对。"
            elif _answers_match(expected_answers, blind_answer, is_choice=is_choice, options=norm_opts):
                status = "MATCH"
                reason = "盲解答案与标准答案一致。"
            elif _is_human_only_question(item):
                status = "NEEDS_HUMAN"
                reason = "主观/证明/长答案题存在表述差异，转入人工抽检。"
            else:
                status = "MISMATCH"
                reason = f"盲解答案「{blind_answer}」与参考答案「{expected_joined}」不一致。"

        counts[status] += 1
        out_entry: dict[str, Any] = {
            "question_no": q_no,
            "question_id": qid,
            "section_title": item["section_title"],
            "qtype": str(q.get("qtype") or sec_type),
            "status": status,
            "expected_answers": expected_answers,
            "blind_answer": blind_answer,
            "reason": reason,
        }
        if script_ver is not None:
            out_entry["script_verification"] = script_ver
            out_entry["script_override"] = script_override
        out_items.append(out_entry)

    return {
        "total": len(out_items),
        "counts": counts,
        "items": out_items,
    }


# =============================================================================
# Layer 3: High-Risk Human 2-Minute Spot-Check List Generator (Markdown + JSON)
# =============================================================================

_REASON_LABELS: dict[str, str] = {
    "blind_mismatch": "盲解分歧",
    "blind_unsolvable": "盲解判定无解/缺条件",
    "blind_needs_human": "盲解待人工复核",
    "gate_failure": "硬门槛告警",
    "finale_problem": "压轴高分题",
    "geometry_proof": "几何证明题",
    "diagram_experiment": "带图实验探究题",
}


_RAW_SCRIPT_KV_RE = re.compile(
    r"\b(?:assertions_passed|counterexample_found|script_status)\s*=\s*[A-Za-z0-9_]+\b"
)


def _format_expected_answers_text(expected_answers: Any) -> str:
    if isinstance(expected_answers, list):
        return " | ".join(str(a or "").strip() for a in expected_answers if str(a or "").strip())
    return str(expected_answers or "").strip()


def _split_and_clean_reason(raw_reason: str) -> tuple[str, str]:
    """Split trailing '; 脚本证据：...' into (clean_chinese_summary, raw_evidence)."""
    text = str(raw_reason or "").strip()
    evidence = ""
    if "；脚本证据：" in text:
        text, evidence = text.split("；脚本证据：", 1)
        evidence = evidence.strip().rstrip("。")
    elif "脚本证据：" in text:
        text, evidence = text.split("脚本证据：", 1)
        evidence = evidence.strip().rstrip("。")
    # Remove raw English key=value debug tokens if any leaked into fallback reason text
    text = re.sub(r"（\s*script_status\s*=\s*[A-Za-z0-9_]+\s*[；;]\s*", "（", text)
    text = re.sub(r"[；;]\s*script_status\s*=\s*[A-Za-z0-9_]+", "", text)
    text = _RAW_SCRIPT_KV_RE.sub("", text)
    text = re.sub(r"【代码实算强制拦截】[\s,，、；;]*", "【代码实算拦截】", text)
    text = re.sub(r"[,，]\s*[,，]+", "，", text).strip(" ；;，,")
    return text, evidence


def _describe_script_block_reasons(b_status: str, script_ver: dict[str, Any]) -> str:
    parts: list[str] = []
    s_passed = script_ver.get("assertions_passed")
    s_counter = bool(script_ver.get("counterexample_found"))
    s_status = str(script_ver.get("script_status") or "").strip().upper()
    s_unsolvable = bool(script_ver.get("unsolvable"))

    if s_passed is False:
        parts.append("代码实算校验未通过")
    if s_counter:
        parts.append("发现反例")
    if s_unsolvable or s_status in _SCRIPT_UNSOLVABLE_STATUSES:
        parts.append("条件不足/原命题不成立")
    elif s_status in _SCRIPT_FAIL_STATUSES and not parts:
        parts.append("代码实算校验失败")

    if not parts:
        if b_status == "UNSOLVABLE":
            parts.append("实算判定条件不足或无解")
        else:
            parts.append("实算结论与参考答案矛盾")
    return "、".join(parts)


def _format_blind_spot_check_notes(b_item: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Build teacher-readable Chinese check_notes and separate compact technical_notes."""
    b_status = str(b_item.get("status") or "").strip().upper()
    exp_txt = _format_expected_answers_text(b_item.get("expected_answers"))
    blind_ans = str(b_item.get("blind_answer") or "").strip()
    raw_reason = str(b_item.get("reason") or "").strip()
    script_ver = (
        b_item.get("script_verification")
        if isinstance(b_item.get("script_verification"), dict)
        else None
    )
    script_override = bool(b_item.get("script_override"))

    notes: list[str] = []
    tech_notes: list[str] = []

    def _add_tech(val: str) -> None:
        cleaned = re.sub(r"\s*\r?\n\s*", " ; ", str(val or "").strip())
        if cleaned and cleaned not in tech_notes:
            tech_notes.append(cleaned)

    is_script_failure = False
    if script_ver is not None:
        s_status_chk = str(script_ver.get("script_status") or "").strip().upper()
        is_script_failure = bool(
            script_override
            or script_ver.get("assertions_passed") is False
            or script_ver.get("counterexample_found")
            or script_ver.get("unsolvable")
            or s_status_chk in _SCRIPT_UNSOLVABLE_STATUSES
            or s_status_chk in _SCRIPT_FAIL_STATUSES
        )

    if b_status in ("MISMATCH", "UNSOLVABLE"):
        if script_ver is not None and is_script_failure:
            block_reason = _describe_script_block_reasons(b_status, script_ver)
            if b_status == "UNSOLVABLE" and "条件不足" not in block_reason and "无解" not in block_reason:
                notes.append(f"【代码实算拦截】拦截原因：{block_reason}（原题条件不足或命题不成立，需必改）。")
            else:
                notes.append(f"【代码实算拦截】拦截原因：{block_reason}。")
            s_ans = str(script_ver.get("computed_answer") or "").strip()
            if s_ans:
                notes.append(
                    f"结论对比：脚本实算结论「{s_ans}」 vs 参考答案「{exp_txt or '（空）'}」"
                )
            elif exp_txt:
                if blind_ans and blind_ans != exp_txt:
                    notes.append(f"结论对比：参考答案「{exp_txt}」 vs 盲解答案「{blind_ans}」")
                else:
                    notes.append(f"参考答案：「{exp_txt}」（脚本实算校验未通过，请复核题干与答案）")
            s_ev = str(script_ver.get("evidence") or "").strip()
            if s_ev:
                _add_tech(s_ev)
        elif script_override or "【代码实算强制拦截】" in raw_reason:
            fallback_flags: list[str] = []
            if "assertions_passed=False" in raw_reason:
                fallback_flags.append("代码实算校验未通过")
            if "counterexample_found=True" in raw_reason:
                fallback_flags.append("发现反例")
            if "矛盾" in raw_reason:
                fallback_flags.append("实算结论与参考答案矛盾")
            block_reason = "、".join(fallback_flags) or (
                "原题条件不足或命题不成立" if b_status == "UNSOLVABLE" else "实算结论与参考答案矛盾"
            )
            notes.append(f"【代码实算拦截】拦截原因：{block_reason}。")
            if exp_txt or blind_ans:
                notes.append(
                    f"结论对比：脚本实算结论「{blind_ans or '（未提供）'}」 vs 参考答案「{exp_txt or '（空）'}」"
                )
            _, ev_part = _split_and_clean_reason(raw_reason)
            if ev_part:
                _add_tech(ev_part)
        elif b_status == "MISMATCH":
            notes.append(f"答案分歧：参考答案「{exp_txt or '（空）'}」 vs 盲解答案「{blind_ans or '（空）'}」")
        else:
            clean_r, ev_part = _split_and_clean_reason(raw_reason)
            notes.append(clean_r or "盲解判定条件不足或无解")
            if ev_part:
                _add_tech(ev_part)
    elif b_status == "NEEDS_HUMAN":
        if script_ver is not None:
            s_status = str(script_ver.get("script_status") or "").strip().upper()
            s_passed = script_ver.get("assertions_passed")
            s_ans = str(script_ver.get("computed_answer") or "").strip()
            s_ev = str(script_ver.get("evidence") or "").strip()
            if s_status in _QUALITATIVE_SCRIPT_STATUSES:
                notes.append("定性/开放题建议人工抽检：核对表述等价性与采分要点。")
            elif s_status == "VERIFIED" and s_passed is True:
                notes.append("数值校验已通过，因含证明或定性表述差异建议人工抽检。")
            else:
                clean_r, _ = _split_and_clean_reason(raw_reason)
                notes.append(clean_r or "盲解标记待人工复核。")
            cmp_ans = blind_ans or s_ans
            if cmp_ans and exp_txt:
                cmp_label = "盲解答案" if blind_ans else "脚本摘要"
                notes.append(f"答案对照：参考答案「{exp_txt}」 ｜ {cmp_label}「{cmp_ans}」")
            elif cmp_ans:
                cmp_label = "盲解答案" if blind_ans else "脚本摘要"
                notes.append(f"{cmp_label}：「{cmp_ans}」")
            tech_parts: list[str] = []
            if blind_ans and s_ans and s_ans != blind_ans:
                tech_parts.append(f"脚本摘要：{s_ans}")
            if s_ev:
                tech_parts.append(f"证据：{s_ev}" if tech_parts else s_ev)
            if tech_parts:
                _add_tech(" ｜ ".join(tech_parts))
        else:
            clean_r, ev_part = _split_and_clean_reason(raw_reason or "盲解标记待人工复核")
            if blind_ans and exp_txt:
                if "参考答案" in clean_r:
                    notes.append(f"{clean_r}（盲解={blind_ans}）" if blind_ans not in clean_r else clean_r)
                else:
                    notes.append(f"{clean_r}（参考答案「{exp_txt}」 ｜ 盲解答案「{blind_ans}」）")
            else:
                notes.append(clean_r or "盲解标记待人工复核")
            if ev_part:
                _add_tech(ev_part)

    return notes, tech_notes


def generate_human_spot_check(
    paper_doc: dict[str, Any],
    *,
    gate_report: dict[str, Any] | None = None,
    blind_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a concise 2-minute human spot-check checklist (both JSON and Markdown)."""
    items = list(_iter_questions(paper_doc))
    effective_gate = gate_report if gate_report is not None else verify_deterministic_gates(paper_doc)

    # Index unparsed_blocks attached right after a question (e.g. "(1) 求证：..." lines kept by text_parser)
    unparsed_by_qid: dict[str, list[str]] = {}
    for ub in paper_doc.get("unparsed_blocks") or []:
        if isinstance(ub, dict) and ub.get("after_id") and ub.get("raw"):
            unparsed_by_qid.setdefault(str(ub["after_id"]), []).append(str(ub["raw"]))

    # Index gate issues by question_id / question_no
    gate_by_qid: dict[str, list[dict[str, Any]]] = {}
    gate_by_qno: dict[int, list[dict[str, Any]]] = {}
    paper_level_gates: list[dict[str, Any]] = []
    for iss in effective_gate.get("issues") or []:
        if iss.get("question_id"):
            gate_by_qid.setdefault(str(iss["question_id"]), []).append(iss)
        elif iss.get("question_no") is not None:
            gate_by_qno.setdefault(int(iss["question_no"]), []).append(iss)
        else:
            paper_level_gates.append(iss)

    # Index blind results by question_id / question_no
    blind_by_qid: dict[str, dict[str, Any]] = {}
    blind_by_qno: dict[int, dict[str, Any]] = {}
    if blind_report:
        for b in blind_report.get("items") or []:
            if b.get("question_id"):
                blind_by_qid[str(b["question_id"])] = b
            if b.get("question_no") is not None:
                blind_by_qno[int(b["question_no"])] = b

    # Identify finale problems: highest-scoring trailing subjective/solution items
    solution_like = [
        it
        for it in items
        if it["section_type"] in ("solution", "short_answer", "calculation")
        or str(it["question"].get("qtype") or "").lower() in ("solution", "calculation")
    ]
    max_pts = max((it["points"] or Decimal("0") for it in items), default=Decimal("0"))
    finale_qids: set[str] = set()
    for it in items:
        pts = it["points"] or Decimal("0")
        lbl = f"{it['section_title']} {it['group_label']}"
        if "压轴" in lbl:
            finale_qids.add(it["question_id"])
        elif pts >= Decimal("10") and it in solution_like[-2:]:
            finale_qids.add(it["question_id"])
    if not finale_qids and solution_like and max_pts >= Decimal("8"):
        last_sol = solution_like[-1]
        if (last_sol["points"] or Decimal("0")) >= max_pts:
            finale_qids.add(last_sol["question_id"])

    flagged: list[dict[str, Any]] = []
    summary_by_reason: dict[str, int] = {k: 0 for k in _REASON_LABELS}

    for it in items:
        q = it["question"]
        grp = it["group"]
        qid = it["question_id"]
        q_no = it["question_no"]
        pts_val = _num(it["points"]) if it["points"] is not None else None
        text_no_ans = _question_full_text(it, include_answers=False)
        extra_ub = unparsed_by_qid.get(qid)
        if extra_ub:
            text_no_ans = f"{text_no_ans}\n" + "\n".join(extra_ub)
        sec_and_text = f"{it['section_title']} {it['group_label']} {text_no_ans}"

        reasons: list[str] = []
        notes: list[str] = []
        tech_notes: list[str] = []

        # 1. Blind solve divergence / unsolvable / needs human review
        b_item = blind_by_qid.get(qid) or blind_by_qno.get(q_no)
        if b_item:
            b_status = b_item.get("status")
            if b_status in ("MISMATCH", "UNSOLVABLE", "NEEDS_HUMAN"):
                if b_status == "MISMATCH":
                    reasons.append("blind_mismatch")
                elif b_status == "UNSOLVABLE":
                    reasons.append("blind_unsolvable")
                else:
                    reasons.append("blind_needs_human")
                b_notes, b_tech = _format_blind_spot_check_notes(b_item)
                notes.extend(b_notes)
                tech_notes.extend(b_tech)

        # 2. Gate failures
        q_gates = gate_by_qid.get(qid) or gate_by_qno.get(q_no) or []
        if q_gates:
            reasons.append("gate_failure")
            notes.extend(f"[{g['severity']}] {g['message']}" for g in q_gates)

        # 3. Finale problem (压轴题)
        if qid in finale_qids:
            reasons.append("finale_problem")
            notes.append("高分压轴/综合题：重点核查最后两问逻辑链、分类讨论是否遗漏及分步给分。")

        # 4. Geometry proof (几何证明题)
        if _PROOF_RE.search(text_no_ans) and _GEOMETRY_RE.search(text_no_ans):
            reasons.append("geometry_proof")
            notes.append("几何证明题：核对辅助线、全等/相似条件充分性与图形标注一致性。")

        # 5. Diagram-based experimental inquiry (带图实验探究题)
        has_exp = bool(_EXPERIMENT_RE.search(sec_and_text))
        has_fig = _has_bound_diagram(q, grp) or _stem_requires_diagram(text_no_ans)
        if has_exp and has_fig:
            reasons.append("diagram_experiment")
            notes.append("带图实验探究题：核对装置图/电路图与题干描述一致、控制变量及现象结论无误。")

        if reasons:
            for r in reasons:
                summary_by_reason[r] = summary_by_reason.get(r, 0) + 1
            priority = "P0" if any(r in ("blind_mismatch", "blind_unsolvable", "gate_failure") for r in reasons) else "P1"
            stem_preview = re.sub(r"\s+", " ", str(q.get("stem") or "")).strip()[:80]
            flagged_entry: dict[str, Any] = {
                "question_no": q_no,
                "question_id": qid,
                "section_title": it["section_title"],
                "points": pts_val,
                "priority": priority,
                "reasons": reasons,
                "reason_labels": [_REASON_LABELS[r] for r in reasons],
                "stem_preview": stem_preview,
                "check_notes": notes,
            }
            if tech_notes:
                flagged_entry["technical_notes"] = tech_notes
            if b_item and isinstance(b_item.get("script_verification"), dict):
                flagged_entry["script_verification"] = b_item["script_verification"]
            flagged.append(flagged_entry)

    # Sort P0 before P1, then by question number
    flagged.sort(key=lambda x: (0 if x["priority"] == "P0" else 1, x["question_no"]))
    p0_items = [f for f in flagged if f["priority"] == "P0"]
    p1_items = [f for f in flagged if f["priority"] != "P0"]

    title = str((paper_doc.get("meta") or {}).get("title") or "理科试卷")
    est_minutes = 2 if len(flagged) <= 8 else min(5, max(2, round(len(flagged) * 0.35)))
    json_payload = {
        "paper_title": title,
        "estimated_minutes": est_minutes,
        "total_questions": len(items),
        "flagged_count": len(flagged),
        "p0_count": len(p0_items),
        "p1_count": len(p1_items),
        "paper_level_alerts": paper_level_gates,
        "summary_by_reason": {k: v for k, v in summary_by_reason.items() if v > 0},
        "items": flagged,
    }

    md_lines: list[str] = [
        f"# 人工 {est_minutes} 分钟高风险抽检清单 — {title}",
        "",
        f"- 全卷题数：{len(items)} 题 ｜ 需重点抽检：**{len(flagged)} 题**（P0 硬矛盾/必改：**{len(p0_items)} 题** ｜ P1 定性/压轴/证明建议抽检：**{len(p1_items)} 题**）",
    ]
    if paper_level_gates:
        md_lines.append("")
        md_lines.append("## 全卷级硬门槛告警")
        for g in paper_level_gates:
            md_lines.append(f"- [ ] **[{g['severity']}]** {g['message']}")

    def _append_spot_items(entries: list[dict[str, Any]]) -> None:
        for f in entries:
            pts_txt = f"（{f['points']} 分）" if f["points"] is not None else ""
            tags = " / ".join(f["reason_labels"])
            md_lines.append(
                f"- [ ] **[{f['priority']}] 第 {f['question_no']} 题{pts_txt}** · `{tags}`（{f['section_title']}）"
            )
            if f["stem_preview"]:
                md_lines.append(f"  - 题干预览：{f['stem_preview']}")
            for note in f["check_notes"]:
                md_lines.append(f"  - 核查要点：{note}")
            if f.get("technical_notes"):
                tech_joined = "；".join(str(t) for t in f["technical_notes"] if str(t).strip())
                if tech_joined:
                    md_lines.append(
                        f"  - <details><summary>技术附注（原始脚本验证证据）</summary><code>{html.escape(tech_joined)}</code></details>"
                    )

    md_lines.append("")
    if not flagged:
        md_lines.append("> 未发现高风险抽检项，建议快速通览版面后即可印发。")
    else:
        if p0_items:
            md_lines.append("## P0 硬矛盾 / 必改错题")
            _append_spot_items(p0_items)
        else:
            md_lines.append("## P0 硬矛盾 / 必改错题")
            md_lines.append("> 无 P0 硬矛盾或必改错题。")
        if p1_items:
            md_lines.append("")
            md_lines.append("## P1 定性 / 压轴 / 证明建议抽检")
            _append_spot_items(p1_items)

    return {
        "json": json_payload,
        "markdown": "\n".join(md_lines) + "\n",
    }


def verify_stem_paper(
    paper_doc: dict[str, Any],
    *,
    blind_results: list[dict[str, Any]] | dict[Any, Any] | str | None = None,
    script_results: list[dict[str, Any]] | dict[Any, Any] | str | None = None,
    forbidden_topics: list[str] | None = None,
    declared_total_score: float | int | None = None,
    expected_question_numbers: list[int] | None = None,
) -> dict[str, Any]:
    """One-shot 3-layer STEM verification pipeline combining Layer 2, Layer 1, and Layer 3."""
    gate_report = verify_deterministic_gates(
        paper_doc,
        forbidden_topics=forbidden_topics,
        declared_total_score=declared_total_score,
        expected_question_numbers=expected_question_numbers,
    )
    blind_pack = strip_answers_for_blind_solve(paper_doc)
    blind_report = (
        compare_blind_solve_results(paper_doc, blind_results if blind_results is not None else [], script_results=script_results)
        if (blind_results is not None or script_results is not None)
        else None
    )
    spot_check = generate_human_spot_check(
        paper_doc,
        gate_report=gate_report,
        blind_report=blind_report,
    )
    return {
        "layer2_gates": gate_report,
        "layer1_blind_solve": {
            "stripped_question_count": len(blind_pack["questions"]),
            "comparison": blind_report,
        },
        "layer3_spot_check": spot_check,
    }
