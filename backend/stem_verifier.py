"""STEM Paper Verification Engine (M4):
- Layer 2: Deterministic hard gates (P0 / P1)
- Layer 1: Answer-stripped blind-solve preparation & comparison (MATCH / MISMATCH / UNSOLVABLE / NEEDS_HUMAN)
- Layer 3: High-risk human 2-minute spot-check list generator (Markdown + JSON)
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from backend.math_verify import equation_answer_error, expression, normalize_math


_FIG_REF_RE = re.compile(
    r"(?:如图所示|如图\s*\d*|如图(?=[，,。：:、\s]|$)|如下图(?:为|示|所示)?|见下图|根据下?图|右图|左图|图\s*[甲乙丙丁\d]+\s*(?:所示|中|为))"
)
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
        if _FIG_REF_RE.search(stem_with_sub) and not _has_bound_diagram(q, grp):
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
            sub_pts = [_to_decimal(sp.get("points")) for sp in subparts]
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
        "请作为独立阅卷专家，仅根据以下去答案版试题独立作答每一题。",
        "若某题条件不足、缺图无法求解或本身无解，请将 status 设为 UNSOLVABLE；若为开放/证明/作文题请将 status 设为 NEEDS_HUMAN 并给出关键思路。",
        '请以 JSON 数组返回：[{"question_no": 1, "answer": "最终答案", "status": "SOLVED|UNSOLVABLE|NEEDS_HUMAN", "reasoning": "简明依据"}]',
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
                    if sp_txt:
                        prompt_lines.append(f"   ({sp_idx}) {sp_txt}")

    return {
        "paper_without_answers": stripped,
        "questions": questions_out,
        "blind_solve_prompt": "\n".join(prompt_lines),
    }


def _strip_var_prefix(val: str) -> str:
    s = normalize_math(val)
    s = re.sub(r"^[a-zA-Z](?:_?\d)?=", "", s)
    return s.strip()


def _math_values_equivalent(a: str, b: str) -> bool:
    import sympy as sp

    na = _strip_var_prefix(a)
    nb = _strip_var_prefix(b)
    if not na or not nb:
        return False
    if na.lower() == nb.lower():
        return True
    try:
        x = sp.Symbol("x", real=True)
        ea, _ = expression(na, x)
        eb, _ = expression(nb, x)
        diff = sp.simplify(ea.doit() - eb.doit())
        return diff == 0
    except Exception:
        return False


def _normalize_plain_answer(text: str) -> str:
    s = str(text or "").strip().lower()
    s = re.sub(r"[\s。，,；;：:、.．!?？！'\"`“”‘’()（）]+", "", s)
    return s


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
            return all(
                _normalize_plain_answer(ep) == _normalize_plain_answer(bp)
                or _math_values_equivalent(ep, bp)
                for ep, bp in zip(exp_parts, blind_parts)
            )

    # Single expected answer (or any accepted variant)
    exp_joined = " ".join(str(a).strip() for a in expected_list if str(a).strip())
    if _normalize_plain_answer(exp_joined) == _normalize_plain_answer(blind):
        return True
    if _math_values_equivalent(exp_joined, blind):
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


def _index_blind_results(
    blind_results: list[dict[str, Any]] | dict[Any, Any],
) -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_no: dict[int, dict[str, Any]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    if isinstance(blind_results, dict):
        for k, v in blind_results.items():
            entry = v if isinstance(v, dict) else {"answer": str(v)}
            if isinstance(k, int) and not isinstance(k, bool):
                by_no[k] = entry
            elif isinstance(k, str):
                if k.strip().isdigit():
                    by_no[int(k.strip())] = entry
                by_id[k.strip()] = entry
    elif isinstance(blind_results, list):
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


def compare_blind_solve_results(
    paper_doc: dict[str, Any],
    blind_results: list[dict[str, Any]] | dict[Any, Any],
) -> dict[str, Any]:
    """Compare gold answers in paper_doc against independent blind-solve outputs.
    Classifies every question into: MATCH | MISMATCH | UNSOLVABLE | NEEDS_HUMAN.
    """
    by_no, by_id = _index_blind_results(blind_results)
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
        blind_answer = str((entry or {}).get("answer") or "").strip()
        blind_status_hint = str((entry or {}).get("status") or "").strip().upper()
        blind_reason = str((entry or {}).get("reasoning") or (entry or {}).get("reason") or "").strip()

        status: str
        reason: str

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
        out_items.append(
            {
                "question_no": q_no,
                "question_id": qid,
                "section_title": item["section_title"],
                "qtype": str(q.get("qtype") or sec_type),
                "status": status,
                "expected_answers": expected_answers,
                "blind_answer": blind_answer,
                "reason": reason,
            }
        )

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
        has_fig = _has_bound_diagram(q, grp) or bool(_FIG_REF_RE.search(text_no_ans))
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
    blind_results: list[dict[str, Any]] | dict[Any, Any] | None = None,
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
        compare_blind_solve_results(paper_doc, blind_results)
        if blind_results is not None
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
