"""Blind for stem verifier."""
from __future__ import annotations

from backend.domain.questions import _normalize_option_item
from backend.quality.media import _has_bound_diagram
from copy import deepcopy
from typing import Any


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
