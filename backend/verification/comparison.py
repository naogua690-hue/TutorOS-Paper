"""Comparison for stem verifier."""
from __future__ import annotations

from backend.domain.questions import _is_choice_question, _iter_questions, _normalize_option_item
from backend.quality.subjects import _UNSOLVABLE_HINT_RE
from backend.verification.equivalence import _answers_match
from backend.verification.scripts import (
    _QUALITATIVE_SCRIPT_STATUSES,
    _SCRIPT_FAIL_STATUSES,
    _SCRIPT_UNSOLVABLE_STATUSES,
    _is_human_only_question,
    _normalize_script_record,
    _reconcile_verified_script_summary,
    parse_script_output,
)
from typing import Any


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

    subject_id = str((paper_doc.get("meta") or {}).get("subject_id") or "").strip().lower()
    for item in _iter_questions(paper_doc):
        q = item["question"]
        q_no = item["question_no"]
        seq_no = item["seq_no"]
        qid = item["question_id"]
        sec_type = item["section_type"]
        is_choice = _is_choice_question(q, sec_type, subject_id=subject_id)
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
