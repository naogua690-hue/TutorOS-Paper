"""Transactional merge guard for single-question repair.

Enforces three invariants before committing a repaired question into a PaperDocument:
1. All non-target questions are 100% field-identical and total question count is unchanged.
2. Target question stem is non-empty, and originally non-empty answers/rubric/explanation
   must not become empty after repair.
3. Target question effective score and total paper score must not drift unless explicitly allowed.

On any failure, the merge is automatically rejected and the original document is returned untouched.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from typing import Any

from backend.domain.scores import _num, effective_question_score


def _non_empty_list(items: Any) -> bool:
    if not isinstance(items, list):
        return False
    return any(str(x).strip() for x in items)


def _doc_question_index(doc: dict[str, Any]) -> tuple[list[tuple[str, dict[str, Any], dict[str, Any]]], Decimal]:
    entries: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    total = Decimal("0")
    for sec in doc.get("sections") or []:
        for grp in sec.get("groups") or []:
            for q in grp.get("questions") or []:
                entries.append((str(q.get("id") or ""), sec, q))
                pts, _ = effective_question_score(q, sec)
                if pts is not None:
                    total += pts
    return entries, total


def _fail(original_doc: dict[str, Any], errors: list[str], before_total: Decimal) -> dict[str, Any]:
    val = _num(before_total)
    return {
        "ok": False,
        "doc": deepcopy(original_doc),
        "errors": errors,
        "rolled_back": True,
        "before_total_score": val,
        "after_total_score": val,
    }


def merge_repaired_question(
    original_doc: dict[str, Any],
    target_question_id: str,
    candidate_question: dict[str, Any],
    *,
    allow_score_change: bool = False,
) -> dict[str, Any]:
    """Transactionally merge a single repaired question into original_doc.

    Returns a dict with ok, doc, errors, rolled_back, before_total_score, after_total_score.
    """
    orig_entries, before_total = _doc_question_index(original_doc)
    target_pos = next((idx for idx, (qid, _, _) in enumerate(orig_entries) if qid == target_question_id), -1)
    if target_pos < 0:
        return _fail(original_doc, [f"未找到目标题 {target_question_id}，已拒绝合回并保留原稿。"], before_total)

    _, target_sec, orig_q = orig_entries[target_pos]
    errors: list[str] = []

    # Invariant 2: Target content non-empty and no non-empty -> empty regression
    cand_stem = str(candidate_question.get("stem") or "").strip()
    cand_subparts = candidate_question.get("subparts") or []
    has_subpart_stem = any(str(sp.get("stem") or "").strip() for sp in cand_subparts if isinstance(sp, dict))
    if not cand_stem and not has_subpart_stem:
        errors.append("目标题修后题干为空，已拒绝合回并回滚原稿。")

    if _non_empty_list(orig_q.get("answers")) and not _non_empty_list(candidate_question.get("answers")):
        errors.append("目标题原答案非空，修后答案变为空，已拒绝合回并回滚原稿。")

    if _non_empty_list(orig_q.get("rubric")) and not _non_empty_list(candidate_question.get("rubric")):
        errors.append("目标题原评分要点非空，修后评分要点变为空，已拒绝合回并回滚原稿。")

    if str(orig_q.get("explanation") or "").strip() and not str(candidate_question.get("explanation") or "").strip():
        errors.append("目标题原解析非空，修后解析变为空，已拒绝合回并回滚原稿。")

    # Build merged candidate document preserving original question id and qtype if candidate omitted/downgraded it
    merged_doc = deepcopy(original_doc)
    merged_q = deepcopy(candidate_question)
    merged_q["id"] = orig_q["id"]
    if orig_q.get("qtype") == "writing" and merged_q.get("qtype") != "writing":
        merged_q["qtype"] = "writing"

    replaced = False
    for sec in merged_doc.get("sections") or []:
        for grp in sec.get("groups") or []:
            questions = grp.get("questions") or []
            for i, q in enumerate(questions):
                if q.get("id") == target_question_id:
                    questions[i] = merged_q
                    replaced = True
                    break
            if replaced:
                break
        if replaced:
            break

    if not replaced:
        errors.append(f"合回目标题 {target_question_id} 失败，已回滚原稿。")

    after_entries, after_total = _doc_question_index(merged_doc)

    # Invariant 1: Question count and non-target questions 100% field-identical
    if len(after_entries) != len(orig_entries):
        errors.append(
            f"合回后题量变化（原 {len(orig_entries)} 题，修后 {len(after_entries)} 题），已拒绝合回并回滚原稿。"
        )
    else:
        for (orig_id, _, oq), (after_id, _, aq) in zip(orig_entries, after_entries):
            if orig_id == target_question_id:
                continue
            if orig_id != after_id or oq != aq:
                errors.append(f"非目标题 {orig_id} 被意外改动，已拒绝合回并回滚原稿。")
                break

    # Invariant 3: Effective score & total score invariance
    if not allow_score_change:
        orig_pts, _ = effective_question_score(orig_q, target_sec)
        cand_pts, _ = effective_question_score(merged_q, target_sec)
        if orig_pts is not None and cand_pts is not None and abs(orig_pts - cand_pts) > Decimal("0.0001"):
            errors.append(
                f"目标题分值发生未声明漂移（原 {orig_pts:g} 分，修后 {cand_pts:g} 分），已拒绝合回并回滚原稿。"
            )
        if abs(before_total - after_total) > Decimal("0.0001"):
            errors.append(
                f"全卷总分发生未声明漂移（原 {before_total:g} 分，修后 {after_total:g} 分），已拒绝合回并回滚原稿。"
            )

    if errors:
        return _fail(original_doc, errors, before_total)

    return {
        "ok": True,
        "doc": merged_doc,
        "errors": [],
        "rolled_back": False,
        "before_total_score": _num(before_total),
        "after_total_score": _num(after_total),
    }
