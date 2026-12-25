"""STEM Paper Verification Engine (M4):
- Layer 2: Deterministic hard gates (P0 / P1)
- Layer 1: Answer-stripped blind-solve preparation & comparison (MATCH / MISMATCH / UNSOLVABLE / NEEDS_HUMAN)
- Layer 3: High-risk human 2-minute spot-check list generator (Markdown + JSON)
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Any

from backend.math_verify import equation_answer_error, expression, normalize_math


_FIG_REF_RE = re.compile(
    r"(?:如图所示"
    r"|如图\s*\d+"
    r"|如图\s*[（(]\s*\d+\s*[）)]"
    r"|如图(?:中|[甲乙丙丁])"
    r"|如图(?=[，,。：:、\s]|$)"
    r"|如下图(?:为|示|所示)?"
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
    combined_raw = f"{q.get('stem') or ''} {grp.get('passage_body') or ''}"
    if "<svg" in combined_raw.lower():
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

    computed_total = Decimal("0")
    explicit_numbers: list[int] = []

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

        # 1. P0: Stem references figure ("如图/如图所示" etc.) without bound image/SVG
        if _stem_requires_diagram(stem_with_sub) and not _has_bound_diagram(q, grp):
            add_issue(
                "P0",
                "missing_diagram",
                f"第 {q_no} 题题干引用了图形（如图/如图所示等），但未绑定图片或 SVG 题图。",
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
                valid_set = set(keys) & _VALID_CHOICE_LETTERS if keys else _VALID_CHOICE_LETTERS
                if not valid_set:
                    valid_set = _VALID_CHOICE_LETTERS
                bad_ans: list[str] = []
                for ans in answers:
                    cleaned = re.sub(r"[\s.．、,，;；]+", "", ans)
                    # Allow single A-D or multi-choice combinations of A-D (each char in A-D and valid_set)
                    if not cleaned or any(ch not in _VALID_CHOICE_LETTERS or ch not in valid_set for ch in cleaned):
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

        # 5. Reuse deterministic equation solver sanity check when applicable
        if not _is_choice_question(q, sec_type):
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
    return {
        "passed": p0_count == 0,
        "p0_count": p0_count,
        "p1_count": p1_count,
        "issues": issues,
        "summary": {
            "question_count": len(items),
            "computed_total_score": _num(computed_total),
            "declared_total_score": _num(declared_total) if declared_total is not None else None,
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
    """Strip all answers, explanations, and rubrics from paper_doc for independent blind solving."""
    stripped = deepcopy(paper_doc)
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
_SUBPART_ANS_SPLIT_RE = re.compile(r"(?:^|[;；\n])\s*[（(]\s*(\d{1,2})\s*[）)]\s*")
_COORD_PAIR_RE = re.compile(r"^(?:[A-Za-z](?:_?\d)?\s*)?\(\s*([^,，()]+)\s*[,，]\s*([^,，()]+)\s*\)$")
_SCI_NOTATION_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)[eE]([+-]?\d+)(?![A-Za-z0-9_])")
_TRAILING_UNIT_RE = re.compile(
    r"^(.*?)(?:°|℃|cm|mm|m|km|kg|g|mg|mL|L|N|Pa|V|A|Ω|s|min|h|元|本|个|度|小时|分钟|秒|米|厘米|克|千克|牛|帕|伏|安|欧)(?:\^\d|\^\{\-?\d+\}|/[A-Za-z0-9^]+)?$"
)


def _clean_latex_text(val: str) -> str:
    s = str(val or "").strip()
    s = s.replace("$", "")
    while True:
        updated = _LATEX_TEXT_CMD_RE.sub(r"\1", s)
        if updated == s:
            break
        s = updated
    s = re.sub(r"\^(?:\{\\circ\}|\\circ)", "°", s)
    s = s.replace(r"\,", "").replace(r"\;", "").replace(r"\!", "")
    s = s.replace(r"\le", "<=").replace(r"\leq", "<=").replace("≤", "<=")
    s = s.replace(r"\ge", ">=").replace(r"\geq", ">=").replace("≥", ">=")
    s = s.replace(r"\times", "*").replace(r"\cdot", "*").replace("×", "*")
    s = s.replace(r"\Omega", "Ω")
    while True:
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)
        if updated == s:
            break
        s = updated
    return s.strip()


def _strip_var_prefix(val: str) -> str:
    s = _clean_latex_text(val)
    s = normalize_math(s)
    # Strip trailing domain constraint like (0<=x<=40) when comparing formulas like y=-2x+240
    s = re.sub(r"\([^()]*[<>]=?[^()]*\)$", "", s).strip()
    # Expand scientific notation e.g. 2e7 -> 2*10**7, 8e-4 -> 8*10**(-4)
    s = _SCI_NOTATION_RE.sub(r"(\1*10**(\2))", s)
    # Strip leading variable assignment such as x=, y=, AD=, CF=, BE=, x_1=
    s = re.sub(r"^(?:[A-Za-z]{1,3}(?:_?[0-9A-Za-z])?)\s*=", "", s)
    return s.strip()


def _extract_unit_and_value(val: str) -> tuple[str, str]:
    s = _clean_latex_text(val)
    s = re.sub(r"\s+", "", s)
    m = _TRAILING_UNIT_RE.match(s)
    if m and m.group(1) and re.search(r"\d", m.group(1)):
        unit = s[len(m.group(1)):]
        return m.group(1), unit
    return s, ""


def _math_values_equivalent(a: str, b: str) -> bool:
    import sympy as sp

    # Coordinate pair equivalence e.g. P(2, 4) vs (2, 4) or (7/4, 0) vs (1.75, 0)
    ca = _COORD_PAIR_RE.match(_clean_latex_text(a))
    cb = _COORD_PAIR_RE.match(_clean_latex_text(b))
    if ca and cb:
        return _math_values_equivalent(ca.group(1), cb.group(1)) and _math_values_equivalent(
            ca.group(2), cb.group(2)
        )

    # Handle matching physical/currency units (e.g. 2.0 N vs 2 N, 105° vs 105^\circ)
    va, ua = _extract_unit_and_value(a)
    vb, ub = _extract_unit_and_value(b)
    if ua and ub and ua.lower() == ub.lower():
        a, b = va, vb
    elif ua == "°" and not ub:
        a = va
    elif ub == "°" and not ua:
        b = vb

    na = _strip_var_prefix(a)
    nb = _strip_var_prefix(b)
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
        return False


def _normalize_plain_answer(text: str) -> str:
    s = _clean_latex_text(text).lower()
    s = re.sub(r"[\s。，,；;：:、.．!?？！'\"`“”‘’()（）]+", "", s)
    return s


def _split_numbered_subpart_answers(text: str) -> list[tuple[int, str]]:
    """Split '(1) ...；(2) ...' answer string into ordered [(1, ...), (2, ...)] pairs."""
    s = str(text or "").strip()
    matches = list(_SUBPART_ANS_SPLIT_RE.finditer(s))
    if len(matches) < 2:
        return []
    out: list[tuple[int, str]] = []
    for idx, m in enumerate(matches):
        num = int(m.group(1))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(s)
        body = s[start:end].strip().strip("；;。.")
        out.append((num, body))
    return out


def _single_part_match(exp: str, blind: str) -> bool:
    if _normalize_plain_answer(exp) == _normalize_plain_answer(blind):
        return True
    if _math_values_equivalent(exp, blind):
        return True
    # Multi-item within a single subpart (e.g. "A_1(2,-1), B_1(5,1)" or "C(18,0) 或 C(7/4,0)")
    exp_items = [p.strip() for p in re.split(r"或|(?<!\()\s*[、;；]\s*", exp) if p.strip()]
    blind_items = [p.strip() for p in re.split(r"或|(?<!\()\s*[、;；]\s*", blind) if p.strip()]
    if len(exp_items) > 1 and len(exp_items) == len(blind_items):
        unmatched = list(blind_items)
        for ei in exp_items:
            found_idx = next(
                (
                    i
                    for i, bi in enumerate(unmatched)
                    if _normalize_plain_answer(ei) == _normalize_plain_answer(bi)
                    or _math_values_equivalent(ei, bi)
                ),
                None,
            )
            if found_idx is None:
                return False
            unmatched.pop(found_idx)
        return True
    return False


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
    # Multi-root equation sets like "x1=1, x2=-2" vs "-2或1"
    exp_roots = [p.strip() for p in re.split(r"或|[,，、;；]", exp_joined) if p.strip()]
    blind_roots = [p.strip() for p in re.split(r"或|[,，、;；]", blind) if p.strip()]
    if len(exp_roots) > 1 and len(exp_roots) == len(blind_roots):
        unmatched = list(blind_roots)
        for er in exp_roots:
            found_idx = next(
                (i for i, br in enumerate(unmatched) if _math_values_equivalent(er, br)),
                None,
            )
            if found_idx is None:
                return False
            unmatched.pop(found_idx)
        return True
    return False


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
    for key in ("script_output", "script_result", "stdout"):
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

        # 1. Blind solve divergence / unsolvable / needs human review
        b_item = blind_by_qid.get(qid) or blind_by_qno.get(q_no)
        if b_item:
            b_status = b_item.get("status")
            if b_status == "MISMATCH":
                reasons.append("blind_mismatch")
                if b_item.get("script_override"):
                    notes.append(str(b_item.get("reason") or f"参考答案={b_item.get('expected_answers')} vs 盲解={b_item.get('blind_answer')}"))
                else:
                    notes.append(
                        f"参考答案={b_item.get('expected_answers')} vs 盲解={b_item.get('blind_answer')}"
                    )
            elif b_status == "UNSOLVABLE":
                reasons.append("blind_unsolvable")
                notes.append(str(b_item.get("reason") or "盲解判定条件不足或无解"))
            elif b_status == "NEEDS_HUMAN":
                reasons.append("blind_needs_human")
                b_reason = str(b_item.get("reason") or "盲解标记待人工复核").strip()
                b_ans = str(b_item.get("blind_answer") or "").strip()
                exp_ans = b_item.get("expected_answers")
                if b_ans and exp_ans:
                    notes.append(f"{b_reason}（参考答案={exp_ans} vs 盲解={b_ans}）")
                else:
                    notes.append(b_reason)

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
            flagged.append(
                {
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
            )

    # Sort P0 before P1, then by question number
    flagged.sort(key=lambda x: (0 if x["priority"] == "P0" else 1, x["question_no"]))

    title = str((paper_doc.get("meta") or {}).get("title") or "理科试卷")
    est_minutes = 2 if len(flagged) <= 8 else min(5, max(2, round(len(flagged) * 0.35)))
    json_payload = {
        "paper_title": title,
        "estimated_minutes": est_minutes,
        "total_questions": len(items),
        "flagged_count": len(flagged),
        "paper_level_alerts": paper_level_gates,
        "summary_by_reason": {k: v for k, v in summary_by_reason.items() if v > 0},
        "items": flagged,
    }

    md_lines: list[str] = [
        f"# 人工 {est_minutes} 分钟高风险抽检清单 — {title}",
        "",
        f"- 全卷题数：{len(items)} 题 ｜ 需重点抽检：**{len(flagged)} 题**",
    ]
    if paper_level_gates:
        md_lines.append("")
        md_lines.append("## 全卷级硬门槛告警")
        for g in paper_level_gates:
            md_lines.append(f"- [ ] **[{g['severity']}]** {g['message']}")

    md_lines.append("")
    if not flagged:
        md_lines.append("> 未发现高风险抽检项，建议快速通览版面后即可印发。")
    else:
        md_lines.append("## 重点抽检题目")
        for f in flagged:
            pts_txt = f"（{f['points']} 分）" if f["points"] is not None else ""
            tags = " / ".join(f["reason_labels"])
            md_lines.append(
                f"- [ ] **[{f['priority']}] 第 {f['question_no']} 题{pts_txt}** · `{tags}`（{f['section_title']}）"
            )
            if f["stem_preview"]:
                md_lines.append(f"  - 题干预览：{f['stem_preview']}")
            for note in f["check_notes"]:
                md_lines.append(f"  - 核查要点：{note}")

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
