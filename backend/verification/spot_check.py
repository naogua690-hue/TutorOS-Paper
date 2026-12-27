"""Spot check for stem verifier."""
from __future__ import annotations

import html
import re
from backend.domain.questions import _iter_questions, _num
from backend.quality.media import _has_bound_diagram, _stem_requires_diagram
from backend.quality.subjects import (
    _EXPERIMENT_RE,
    _GEOMETRY_RE,
    _PROOF_RE,
    _question_full_text,
    verify_deterministic_gates,
)
from backend.verification.scripts import (
    _QUALITATIVE_SCRIPT_STATUSES,
    _SCRIPT_FAIL_STATUSES,
    _SCRIPT_UNSOLVABLE_STATUSES,
)
from decimal import Decimal
from typing import Any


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
