"""Preflight for draft check."""
from __future__ import annotations

from backend.domain.scores import _num, effective_question_score
from backend.quality.checks import check_paper
from copy import deepcopy
from decimal import Decimal
from typing import Any, Callable


_UNREADY_P0_CODE_MAP = {
    "rubric_render_conflict": "rubric_render_conflict",
    "rubric_score_mismatch": "rubric_score_mismatch",
    "dangling_figure_ref": "missing_diagram",
    "dangling_table_ref": "missing_table",
    "option_conflict": "option_conflict",
    "declared_total_score_mismatch": "declared_total_score_mismatch",
    "subpart_score_sum_mismatch": "subpart_score_sum_mismatch",
    "unparsed_question_field": "parse_loss",
}


def collect_unready_p0_items(
    doc: dict[str, Any],
    *,
    report: dict[str, Any] | None = None,
    has_asset: Callable[[str], bool] | None = None,
) -> list[dict[str, Any]]:
    """Collect paper and question blockers for both preflight and export."""
    rep = report if report is not None else check_paper(doc, has_asset=has_asset)
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for issue in rep.get("issues") or []:
        raw_code = str(issue.get("code") or "")
        mapped = _UNREADY_P0_CODE_MAP.get(raw_code)
        if not mapped:
            continue
        qid = str(issue.get("entity_id") or "")
        is_paper = raw_code in ("declared_total_score_mismatch", "unparsed_question_field")
        key = (qid, mapped)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "scope": "paper" if is_paper else "question",
                "question_id": "" if is_paper else qid,
                "question_no": None if is_paper else issue.get("question_no"),
                "code": mapped,
                "raw_code": raw_code,
                "group_id": issue.get("group_id"),
                "message": str(issue.get("message") or ""),
            }
        )
    items.sort(key=lambda x: (x["question_no"] if isinstance(x.get("question_no"), int) else 10**9, x["code"]))
    return items


def describe_blockers(items: list[dict[str, Any]]) -> str:
    parts = [i["message"] for i in items if i["scope"] == "paper"]
    questions = [i for i in items if i["scope"] == "question"]
    numbers = sorted({i["question_no"] for i in questions if i["question_no"] is not None})
    if numbers:
        parts.append("第 " + "、".join(map(str, numbers)) + " 题未就绪。")
    if any(i["question_no"] is None for i in questions):
        parts.append("有未编号的题目需要核对。")
    return "".join(parts)


def plan_export(
    doc: dict[str, Any],
    *,
    has_asset: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Build export preflight summary: skipped questions/groups, renumbering, new total, and filtered doc."""
    report = check_paper(doc, has_asset=has_asset)
    errors = report["errors"]
    unready_items = collect_unready_p0_items(doc, report=report)
    unready_question_ids = list(dict.fromkeys(item["question_id"] for item in unready_items if item["question_id"]))
    unready_question_nos = sorted(
        {int(item["question_no"]) for item in unready_items if isinstance(item.get("question_no"), int)}
    )

    bad_group_ids: set[str] = set()
    bad_question_ids: set[str] = set()
    reasons_by_entity: dict[str, list[str]] = {}

    for err in errors:
        eid = err["entity_id"]
        reasons_by_entity.setdefault(eid, []).append(err["message"])
        gid = err.get("group_id")
        if err.get("question_no") is None and gid:
            bad_group_ids.add(gid)
        elif err.get("question_no") is not None:
            bad_question_ids.add(eid)

    # Also mark parent question if a subpart had an error, and mark whole group if shared-blank cloze/grammar/word_bank has broken question
    q_to_group: dict[str, str] = {}
    group_types: dict[str, tuple[str, bool]] = {}
    for sec in doc.get("sections", []):
        stype = sec.get("section_type", "general")
        for grp in sec.get("groups", []):
            gid = grp["id"]
            group_types[gid] = (stype, bool(grp.get("passage_body")))
            for q in grp.get("questions", []):
                qid = q["id"]
                q_to_group[qid] = gid
                for p in q.get("subparts", []):
                    if p["id"] in bad_question_ids:
                        bad_question_ids.add(qid)
                        reasons_by_entity.setdefault(qid, []).extend(reasons_by_entity.get(p["id"], []))

    for qid in list(bad_question_ids):
        gid = q_to_group.get(qid)
        if gid:
            stype, has_passage = group_types[gid]
            if has_passage and stype in ("cloze", "grammar", "word_bank", "translation"):
                bad_group_ids.add(gid)

    skipped: list[dict[str, Any]] = []
    number_map: dict[str, int] = {}
    filtered = deepcopy(doc)
    filtered["sections"] = []

    orig_no = 0
    new_no = 0
    new_total = Decimal("0")

    for sec in doc.get("sections", []):
        new_sec = deepcopy(sec)
        new_sec["groups"] = []
        for grp in sec.get("groups", []):
            gid = grp["id"]
            grp_questions = grp.get("questions", [])
            if gid in bad_group_ids:
                grp_reasons = list(reasons_by_entity.get(gid, []))
                orig_nos = []
                for q in grp_questions:
                    orig_no += 1
                    orig_nos.append(orig_no)
                    grp_reasons.extend(reasons_by_entity.get(q["id"], []))
                skipped.append(
                    {
                        "scope": "group",
                        "entity_id": gid,
                        "original_numbers": orig_nos,
                        "reasons": list(dict.fromkeys(grp_reasons)) or ["共享材料题组存在硬错，整组跳过"],
                    }
                )
                continue

            new_grp = deepcopy(grp)
            new_grp["questions"] = []
            for q in grp_questions:
                orig_no += 1
                qid = q["id"]
                if qid in bad_question_ids:
                    skipped.append(
                        {
                            "scope": "question",
                            "entity_id": qid,
                            "original_numbers": [orig_no],
                            "reasons": list(dict.fromkeys(reasons_by_entity.get(qid, []))) or ["题目存在硬错"],
                        }
                    )
                    continue
                new_no += 1
                number_map[str(orig_no)] = new_no
                pts, _ = effective_question_score(q, sec)
                if pts is not None:
                    new_total += pts
                new_grp["questions"].append(deepcopy(q))

            if new_grp["questions"]:
                new_sec["groups"].append(new_grp)
        if new_sec["groups"]:
            filtered["sections"].append(new_sec)

    return {
        "can_export": new_no > 0 and not any(e["code"] == "mixed_editions" for e in errors),
        "original_question_count": orig_no,
        "printable_question_count": new_no,
        "skipped": skipped,
        "number_map": number_map,
        "original_total_score": report["total_score"],
        "new_total_score": _num(new_total),
        "unparsed_count": len(doc.get("unparsed_blocks") or []),
        "errors": report["errors"],
        "warnings": report["warnings"],
        "unready_items": unready_items,
        "unready_question_ids": unready_question_ids,
        "unready_question_nos": unready_question_nos,
        "filtered_doc": filtered,
    }
