"""Finalize for text parser."""
from __future__ import annotations

import re

from backend.parsing.questions import (
    _NON_SUBPART_SECTION_TYPES,
    _extract_inline_score,
    _extract_stem_embedded_opts,
    _norm_opt_cmp,
    _remap_q_choice_refs,
    _split_inline_subparts,
)
from backend.parsing.sections import _default_qtype
from typing import Any


def _nested_answers(answers: list[str], count: int) -> list[str]:
    """Only collapse clearly nested cases when all parent answers are numbered."""
    if count < 2 or len(answers) <= count:
        return answers
    groups = []
    cases = 0
    for line in answers:
        marker = re.match(r"^[（(](\d{1,2})[）)]", line)
        if marker:
            if int(marker[1]) != len(groups) + 1 or cases == 1:
                return answers
            groups.append([line])
            cases = 0
        elif groups and line.startswith(chr(0x2460 + cases)) and cases < 20 and (
            (not cases and groups[-1][0].endswith(("：", ":"))) or (cases and len(groups[-1]) == cases + 1)
        ):
            groups[-1].append(line)
            cases += 1
        elif cases >= 2 and re.match(r"^(?:所以|综上|因此|故|由此|∴)", line):
            groups[-1].append(line)
        else:
            return answers
    return ["\n".join(g) for g in groups] if len(groups) == count and cases != 1 else answers


def finish_question(
    current_question, current_section, part_seq, source_id, parse_warnings, unparsed_blocks,
) -> int:
    if current_question is not None:
        from backend.print_rules import is_binary_tf_options, map_tf_answer_from_options
        sec_type = current_section["section_type"] if current_section else "general"
        opts = current_question["options"]
        # Reconcile embedded options in stem vs options list (dedup identical, Fail-Closed on conflict)
        if sec_type != "true_false" and current_question.get("stem"):
            stripped_stem, stem_opts = _extract_stem_embedded_opts(current_question["stem"])
            if stem_opts:
                if not opts:
                    current_question["stem"] = stripped_stem
                    current_question["options"] = [{"key": k, "text": t} for k, t in stem_opts]
                    opts = current_question["options"]
                else:
                    opt_map = {o["key"]: o["text"] for o in opts}
                    diffs = []
                    if len(stem_opts) != len(opts):
                        diffs.append("项数不一致")
                    for sk, st in stem_opts:
                        if sk not in opt_map or _norm_opt_cmp(st) != _norm_opt_cmp(opt_map[sk]):
                            diffs.append(sk)
                    if not diffs:
                        current_question["stem"] = stripped_stem
                        parse_warnings.append(
                            {
                                "level": "warning",
                                "code": "option_deduped",
                                "entity_id": current_question["id"],
                                "field": "options",
                                "message": f"题目 {current_question['id']} 题干重复内嵌了与选项列表一致的选项，已自动去重。",
                            }
                        )
                    else:
                        q_span = current_question.get("span") or {"source_id": source_id, "start": 0, "end": 1}
                        reason = f"题目 {current_question['id']} 存在冲突选项（题干内嵌选项与选项列表冲突：{'/'.join(diffs[:4])}）"
                        unparsed_blocks.append(
                            {
                                "span": dict(q_span),
                                "raw": current_question["stem"],
                                "after_id": current_question["id"],
                                "reason": reason,
                            }
                        )
                        parse_warnings.append(
                            {
                                "level": "error",
                                "code": "option_conflict",
                                "entity_id": current_question["id"],
                                "field": "options",
                                "message": f"{reason}，已阻断静默覆盖，请人工核对。",
                            }
                        )
        # Deduplicate extra duplicate-text options (e.g. >4 options containing duplicates) & remap answers/explanation
        if len(opts) > 4:
            norm_seen: dict[str, str] = {}
            deduped: list[dict[str, str]] = []
            key_map: dict[str, str] = {}
            for o in opts:
                nt = _norm_opt_cmp(o["text"])
                if nt and nt in norm_seen:
                    key_map[o["key"]] = norm_seen[nt]
                    continue
                new_k = chr(65 + len(deduped))
                deduped.append({"key": new_k, "text": o["text"]})
                key_map[o["key"]] = new_k
                if nt:
                    norm_seen[nt] = new_k
            if 2 <= len(deduped) < len(opts):
                current_question["options"] = deduped
                opts = deduped
                _remap_q_choice_refs(current_question, key_map)
                parse_warnings.append(
                    {
                        "level": "warning",
                        "code": "option_deduped",
                        "entity_id": current_question["id"],
                        "field": "options",
                        "message": f"题目 {current_question['id']} 存在重复选项，已自动去重并重映射答案与解析。",
                    }
                )

        if (
            not current_question["subparts"]
            and not opts
            and sec_type not in _NON_SUBPART_SECTION_TYPES
            and current_question.get("stem")
        ):
            lead_stem, inline_parts = _split_inline_subparts(current_question["stem"])
            if inline_parts:
                current_question["stem"] = lead_stem
                for raw_pt in inline_parts:
                    part_seq += 1
                    p_clean, p_pts = _extract_inline_score(raw_pt)
                    p_obj: dict[str, Any] = {
                        "id": f"part_{part_seq}",
                        "stem": p_clean,
                        "answers": [],
                        "media": [],
                    }
                    if p_pts is not None:
                        p_obj["points_value"] = p_pts
                    current_question["subparts"].append(p_obj)

        current_question["answers"] = _nested_answers(current_question["answers"], len(current_question["subparts"]))
        if sec_type == "true_false" or is_binary_tf_options(opts):
            if is_binary_tf_options(opts):
                current_question["answers"] = [
                    map_tf_answer_from_options(a, opts) for a in current_question["answers"]
                ]
                current_question["options"] = []
            current_question["qtype"] = "true_false"
        else:
            current_question["qtype"] = _default_qtype(sec_type, bool(opts))
    return part_seq
