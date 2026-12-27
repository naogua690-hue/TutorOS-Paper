"""Subjects for stem verifier."""
from __future__ import annotations

import re
from backend.docx_helpers import LITERAL_NEWLINE_RE
from backend.domain.questions import (
    _VALID_CHOICE_LETTERS,
    _is_choice_question,
    _iter_questions,
    _normalize_option_item,
    _num,
    _to_decimal,
)
from backend.math_verify import equation_answer_error
from backend.quality.media import (
    _HUMANITIES_GATE_SUBJECTS,
    _has_bound_diagram,
    _has_bound_table,
    _stem_requires_diagram,
    _stem_requires_table,
)
from decimal import Decimal
from typing import Any


_DECLARED_TOTAL_RE = re.compile(r"(?:满分|总分|共)\s*(\d+(?:\.\d+)?)\s*分|[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[)）]")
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
        if _is_choice_question(q, sec_type, subject_id=subject_id):
            raw_opts = q.get("options") or []
            norm_opts = [_normalize_option_item(o, idx) for idx, o in enumerate(raw_opts)]
            instruction = item["section"].get("student_direction") or ""
            explicit_four = re.search(r"四个选项|4\s*个选项|A[、,，\s]+B[、,，\s]+C[、,，\s]+D", instruction, re.I)
            required = 4 if explicit_four else 2
            if len(norm_opts) < required or len({k for k, _ in norm_opts}) < required or (
                len({k for k, _ in norm_opts}) < len(norm_opts)
            ):
                add_issue(
                    "P0",
                    "insufficient_options",
                    f"第 {q_no} 题可用选项不足或字母重复（要求至少 {required} 项，当前 {len(norm_opts)} 项）。",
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
                        f"第 {q_no} 题选择题答案 {bad_ans} 不在本题选项范围内。",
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
        if not is_humanities and not _is_choice_question(q, sec_type, subject_id=subject_id):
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
    from backend.quality.language import has_missing_english_essay_scaffold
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
