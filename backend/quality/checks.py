"""Checks for draft check."""
from __future__ import annotations

import re
from backend.domain.choices import _is_valid_multi_choice_answer
from backend.domain.scores import _num, effective_question_score
from backend.print_rules import estimate_recommended_minutes, stated_key
from backend.quality.duplicates import (
    NEAR_DUP_THRESHOLD,
    _basic_dup_section_key,
    _normalize_stem_for_dup,
    _question_dup_signature,
    _section_has_shared_passage,
    stem_similarity,
)
from backend.quality.evidence import review_evidence
from backend.quality.vocabulary import vocabulary_leaks
from backend.quality.language import (
    _is_passage_blank_placeholder_stem,
    has_missing_english_essay_scaffold,
)
from backend.quality.math_syntax import check_math_syntax
from backend.quality.patterns import (
    _BRACKET_PINYIN_RE,
    _CJK_RUN_RE,
    _DICTATION_HINT_RE,
    _EQ_HINT_RE,
    _GENERIC_STOP_ANSWERS,
    _INLINE_BLANK_TOKEN_RE,
    _LEAK_IN_STEM_RE,
    _PINYIN_SAME_STEM_RE,
)
from backend.quality.scoring import _check_scoring_text_consistency, _is_scoring_check_eligible, extra_scored_dimension, verified_rubric_scheme
from backend.quality.structure import _cjk_len, _norm_leak_text, normalize_section_title
from backend.text_parser import KNOWN_SECTION_TYPES
from decimal import Decimal
from typing import Any, Callable


from backend.response_layout import grid_for
from backend.domain.slots import cloze_collision, direction_for, exceeds_limit, resolve, teacher_boundary


def check_paper(
    doc: dict[str, Any],
    *,
    has_asset: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Compute per-version errors and warnings without trusting any imported checks."""
    issues: list[dict[str, Any]] = []
    q_no = 0
    total_score = Decimal("0")

    def add_issue(
        level: str,
        code: str,
        entity_id: str,
        field: str,
        message: str,
        question_no: int | None = None,
        group_id: str | None = None,
    ) -> None:
        item: dict[str, Any] = {
            "level": level,
            "code": code,
            "entity_id": entity_id,
            "field": field,
            "message": message,
        }
        if question_no is not None:
            item["question_no"] = question_no
        if group_id is not None:
            item["group_id"] = group_id
        issues.append(item)

    subject_id = str((doc.get("meta") or {}).get("subject_id") or "").strip().lower()
    is_humanities = subject_id in {"chinese", "english", "social", "zj_social", "history", "politics", "morality"}

    def _check_math_for_subject(text: str) -> list[str]:
        if not text:
            return []
        if is_humanities:
            # Humanities papers may contain plain currency signs ($5) without LaTeX; only check explicit LaTeX spans.
            if "$$" not in text and not re.search(r"\\[A-Za-z]+", text):
                return []
        return check_math_syntax(text)

    boundary = teacher_boundary(doc)
    if boundary:
        add_issue("error", "mixed_editions", boundary, "title",
                  "独立参考答案区或听力稿混入学生题目，请重新分卷后再印。")

    # Imported and saved papers remain exportable. New batch generation blocks these hits.
    for hit in vocabulary_leaks(doc):
        add_issue("warning", "vocabulary_leak", hit.question, "answers",
                  f"第 {hit.number} 题答案 {hit.target} 与前文《{hit.title}》中的 {hit.source} 同词或同根，请换词。",
                  hit.number, hit.group)

    if doc.get("unparsed_blocks"):
        _SUBSTANTIVE_PARSE_LOSS_HINTS = (
            "重复的分值",
            "重复的答案",
            "重复的解析",
            "重复的评分",
            "未匹配题干的",
        )
        for idx, ub in enumerate(doc["unparsed_blocks"]):
            ub_reason = str(ub.get("reason") or "未识别")
            ub_target = ub.get("after_id") or f"unparsed_{idx}"
            if "冲突选项" in ub_reason or "选项冲突" in ub_reason:
                add_issue(
                    "error",
                    "option_conflict",
                    ub_target,
                    "options",
                    f"{ub_reason}（已阻断静默覆盖，请人工核对）",
                )
            elif any(h in ub_reason for h in _SUBSTANTIVE_PARSE_LOSS_HINTS):
                add_issue(
                    "error",
                    "unparsed_question_field",
                    ub_target,
                    "unparsed_blocks",
                    f"解析丢题风险：{ub_reason}，疑似后续题目被上一题吞并，请核对原文。",
                )
            add_issue(
                "warning",
                "unparsed_block",
                ub_target,
                "unparsed_blocks",
                f"存在未归位原文（{ub_reason}），不会进入正式试卷。",
            )

    seen_sections: dict[tuple[str, str], tuple[str, str]] = {}
    seen_basic_sections: dict[str, tuple[str, str]] = {}
    all_questions_meta: list[dict[str, Any]] = []
    all_passages: list[tuple[str, str, str, str]] = []  # (grp_id, sec_id, sec_title, norm_passage)
    flagged_bias_sections: set[str] = set()
    choice_stream: list[tuple[str, str, int, str]] = []  # (sec_id, qid, q_no, letter)

    for sec in doc.get("sections", []):
        sec_id = sec["id"]
        sec_type = sec.get("section_type", "general")
        sec_title = sec.get("title") or ""
        norm_title = normalize_section_title(sec_title)
        sec_key = (norm_title, sec_type)
        has_passage = _section_has_shared_passage(sec)
        basic_key = _basic_dup_section_key(norm_title, sec_type, has_passage)
        if norm_title and not (norm_title == "普通题组" and sec_type == "general"):
            dup_info = seen_sections.get(sec_key) or (seen_basic_sections.get(basic_key) if basic_key else None)
            if dup_info is not None:
                first_id, first_title = dup_info
                add_issue(
                    "warning",
                    "duplicate_section",
                    sec_id,
                    "title",
                    f"大题“{sec_title}”（题型 {sec_type}）与“{first_title}”同题型重复拆分，建议归位合并（首次出现：{first_id}）。",
                )
            else:
                seen_sections[sec_key] = (sec_id, sec_title)
                if basic_key:
                    seen_basic_sections[basic_key] = (sec_id, sec_title)
        if sec_type not in KNOWN_SECTION_TYPES:
            add_issue(
                "warning",
                "unknown_section_type",
                sec_id,
                "section_type",
                f"未识别的大题题型“{sec_type}”，请确认。",
            )

        sec_choice_letters: list[tuple[str, int, str]] = []

        for grp in sec.get("groups", []):
            grp_id = grp["id"]
            passage = grp.get("passage_body") or ""
            grp_questions = grp.get("questions", [])
            slots = resolve(passage, grp_questions, q_no + 1, sec_type)
            direction = sec.get("student_direction") or ""
            for issue in slots.errors:
                add_issue("error", "inline_number_conflict", grp_id, "passage_body", issue, group_id=grp_id)
            if slots.body != passage or direction_for(sec_type, direction, grp_questions, slots, q_no + 1) != direction:
                add_issue("warning", "slot_projection", grp_id, "passage_body",
                          "请核对卷面空位与作答说明，原稿和排版规则存在差异。", group_id=grp_id)
            if passage.strip():
                all_passages.append((grp_id, sec_id, sec_title, _norm_leak_text(passage)))
                if sec_type in ("cloze", "grammar") and grp_questions:
                    blank_nums = {
                        int(m.group(1) or m.group(2) or m.group(3))
                        for m in _INLINE_BLANK_TOKEN_RE.finditer(passage)
                    }
                    if len(blank_nums) < len(grp_questions):
                        add_issue(
                            "warning",
                            "missing_inline_blanks",
                            grp_id,
                            "passage_body",
                            f"大题“{sec_title}”短文仅检测到 {len(blank_nums)} 个内联空位，少于小题数（{len(grp_questions)}），可能存在未挖空泄答，请补齐 (1)____…({len(grp_questions)})____。",
                            group_id=grp_id,
                        )
            for err_msg in _check_math_for_subject(passage):
                add_issue("error", "broken_math", grp_id, "passage_body", f"共享材料公式异常：{err_msg}", group_id=grp_id)

            for m_idx, media in enumerate(grp.get("media", [])):
                if media.get("type") == "image":
                    aid = media.get("asset_id", "")
                    if has_asset is not None and not has_asset(aid):
                        add_issue("error", "missing_image", grp_id, f"media[{m_idx}]", f"共享材料缺图（资产 {aid[:12]} 不存在）。", group_id=grp_id)
                elif media.get("type") == "table":
                    rows = media.get("rows") or []
                    if not rows or any(len(r) != len(rows[0]) for r in rows):
                        add_issue("error", "invalid_table", grp_id, f"media[{m_idx}]", "共享材料表格行列不齐。", group_id=grp_id)

            for local_idx, q in enumerate(grp_questions):
                q_no += 1
                qid = q["id"]
                stem = (q.get("stem") or "").strip()
                options = q.get("options") or []
                answers = q.get("answers") or []
                subparts = q.get("subparts") or []

                for code, field, message in review_evidence(subject_id, grp, q, direction):
                    add_issue("warning", code, qid, field, f"第 {q_no} 题{message}", q_no, grp_id)

                entry = slots.entries.get(local_idx)
                if not options and exceeds_limit(sec_type, sec_title, direction, stem, answers, entry):
                    add_issue("warning", "word_limit", qid, "answers",
                              f"第 {q_no} 题答案与每空一词要求不符，请核对。", q_no, grp_id)
                if sec_type == "cloze" and cloze_collision(passage, entry, q):
                    add_issue("warning", "cloze_article_collision", qid, "answers",
                              f"第 {q_no} 题选项代回后冠词重复，请核对答案键。", q_no, grp_id)
                # Stem required unless question body lives in numbered subparts or passage-based cloze/grammar/word_bank blank
                has_subpart_stems = any((p.get("stem") or "").strip() for p in subparts)
                if not stem and not has_subpart_stems and not (passage and sec_type in ("cloze", "grammar", "word_bank", "translation")):
                    add_issue("error", "missing_stem", qid, "stem", f"第 {q_no} 题缺题干", q_no, grp_id)

                # Definite leakage in student-visible stem
                if _LEAK_IN_STEM_RE.search(stem):
                    add_issue("error", "answer_leak", qid, "stem", f"第 {q_no} 题题干疑似直接泄露答案", q_no, grp_id)

                # Missing answer check (parent or all subparts)
                if not answers:
                    if subparts:
                        if any(not (p.get("answers") or []) for p in subparts):
                            add_issue("error", "missing_answer", qid, "answers", f"第 {q_no} 题缺答案", q_no, grp_id)
                    else:
                        add_issue("error", "missing_answer", qid, "answers", f"第 {q_no} 题缺答案", q_no, grp_id)

                # Options checks
                if options:
                    keys = [o["key"] for o in options]
                    if len(keys) != len(set(keys)):
                        add_issue("error", "duplicate_option_key", qid, "options", f"第 {q_no} 题选项字母重复", q_no, grp_id)
                    for o in options:
                        if not (o.get("text") or "").strip():
                            add_issue("error", "empty_option", qid, "options", f"第 {q_no} 题选项 {o['key']} 内容为空", q_no, grp_id)
                        for err_msg in _check_math_for_subject(o.get("text") or ""):
                            add_issue("error", "broken_math", qid, "options", f"第 {q_no} 题选项 {o['key']} 公式异常：{err_msg}", q_no, grp_id)
                    if answers:
                        valid_keys = set(keys)
                        for ans in answers:
                            ans_text = str(ans)
                            if ans_text.strip() not in valid_keys and not _is_valid_multi_choice_answer(ans_text, valid_keys):
                                add_issue("error", "invalid_answer_key", qid, "answers", f"第 {q_no} 题答案“{ans}”不在选项 {sorted(valid_keys)} 中", q_no, grp_id)
                    if len(options) >= 2 and _PINYIN_SAME_STEM_RE.search(stem):
                        opt_pinyin_lists = [
                            [p.lower() for p in _BRACKET_PINYIN_RE.findall(str(o.get("text") or ""))]
                            for o in options
                        ]
                        if all(len(ps) >= 2 and len(set(ps)) == 1 for ps in opt_pinyin_lists):
                            add_issue(
                                "warning",
                                "pinyin_all_same_options",
                                qid,
                                "options",
                                f"第 {q_no} 题询问读音相同，但全部 {len(options)} 个选项所标括号拼音各自完全相同，疑似干扰项拼音误标导致多解/全对，请核对。",
                                q_no,
                                grp_id,
                            )
                elif q.get("qtype") == "choice" and sec_type != "true_false":
                    add_issue("error", "missing_options", qid, "options", f"第 {q_no} 题为选择题但缺少选项", q_no, grp_id)

                # Math checks on stem, answers, explanation, subparts
                for err_msg in _check_math_for_subject(stem):
                    add_issue("error", "broken_math", qid, "stem", f"第 {q_no} 题题干公式异常：{err_msg}", q_no, grp_id)
                for ans in answers:
                    for err_msg in _check_math_for_subject(ans):
                        add_issue("error", "broken_math", qid, "answers", f"第 {q_no} 题答案公式异常：{err_msg}", q_no, grp_id)
                for err_msg in _check_math_for_subject(q.get("explanation") or ""):
                    add_issue("warning", "broken_math", qid, "explanation", f"第 {q_no} 题解析公式异常：{err_msg}", q_no, grp_id)
                if (
                    options
                    and len(answers) == 1
                    and str(answers[0]).strip().upper() in {"A", "B", "C", "D"}
                    and (q.get("explanation") or "").strip()
                ):
                    sk = stated_key(q.get("explanation") or "")
                    ans_letter = str(answers[0]).strip().upper()
                    if sk is not None and sk != ans_letter:
                        add_issue(
                            "warning",
                            "explanation_answer_mismatch",
                            qid,
                            "explanation",
                            f"第 {q_no} 题解析结论指向选项 {sk}，与答案键 {ans_letter} 不一致，请核对。",
                            q_no,
                            grp_id,
                        )
                for p in subparts:
                    for err_msg in _check_math_for_subject(p.get("stem") or ""):
                        add_issue("error", "broken_math", p["id"], "stem", f"第 {q_no} 题分问公式异常：{err_msg}", q_no, grp_id)
                    for m_idx, media in enumerate(p.get("media", [])):
                        if media.get("type") == "image" and has_asset is not None and not has_asset(media.get("asset_id", "")):
                            add_issue("error", "missing_image", p["id"], f"media[{m_idx}]", f"第 {q_no} 题分问缺图", q_no, grp_id)

                # Question media checks
                for m_idx, media in enumerate(q.get("media", [])):
                    if media.get("type") == "image":
                        aid = media.get("asset_id", "")
                        if has_asset is not None and not has_asset(aid):
                            add_issue("error", "missing_image", qid, f"media[{m_idx}]", f"第 {q_no} 题缺图（资产 {aid[:12]} 不存在）", q_no, grp_id)
                    elif media.get("type") == "table":
                        rows = media.get("rows") or []
                        if not rows or any(len(r) != len(rows[0]) for r in rows):
                            add_issue("error", "invalid_table", qid, f"media[{m_idx}]", f"第 {q_no} 题表格行列不齐", q_no, grp_id)

                # Points check
                pts, pts_warn = effective_question_score(q, sec)
                if pts is not None:
                    total_score += pts
                if pts_warn:
                    add_issue("warning", "score_check", qid, "points_value", f"第 {q_no} 题：{pts_warn}", q_no, grp_id)

                # Subpart score sum vs question points mismatch check (split subparts or inline subparts in stem)
                if pts is not None and pts > 0:
                    sp_pts_list: list[Decimal] = []
                    all_sp_have_pts = len(subparts) >= 2
                    for sp in subparts:
                        raw_sp_pts = sp.get("points_value")
                        if raw_sp_pts is None or raw_sp_pts == "":
                            all_sp_have_pts = False
                            break
                        try:
                            sp_pts_list.append(Decimal(str(raw_sp_pts)))
                        except Exception:
                            all_sp_have_pts = False
                            break
                    optional_choice_cue = bool(
                        stem
                        and re.search(
                            r"(?:任选|选做|选答|选择其中)\s*[一二两三四五\d]+\s*(?:题|问|小题|个|项)"
                            r"|(?:二选一|三选一|四选一|三选二|四选二)"
                            r"|从以下.{0,12}中任选",
                            stem,
                        )
                    )
                    if all_sp_have_pts and sp_pts_list:
                        sp_sum = sum(sp_pts_list, Decimal("0"))
                        optional_ok = optional_choice_cue and all(s <= pts + Decimal("0.01") for s in sp_pts_list)
                        if abs(sp_sum - pts) > Decimal("0.01") and not optional_ok:
                            add_issue(
                                "warning",
                                "subpart_score_sum_mismatch",
                                qid,
                                "points_value",
                                f"第 {q_no} 题：已拆分小问分值之和（{sp_sum:g} 分）与本题分值（{pts:g} 分）不一致，请核对。",
                                q_no,
                                grp_id,
                            )
                    elif not subparts and stem:
                        inline_parts = list(re.finditer(r"[（(]\s*(\d{1,2})\s*[）)]", stem))
                        inline_nums = [int(pm.group(1)) for pm in inline_parts]
                        if len(inline_parts) >= 2 and inline_nums[0] == 1 and inline_nums == list(range(1, len(inline_nums) + 1)):
                            seg_scores: list[Decimal | None] = []
                            rubric_joined = "\n".join(str(r) for r in (q.get("rubric") or []))
                            for p_idx, pm in enumerate(inline_parts):
                                seg_start = pm.end()
                                seg_end = inline_parts[p_idx + 1].start() if p_idx + 1 < len(inline_parts) else len(stem)
                                seg_text = stem[seg_start:seg_end]
                                sm = re.search(r"[（(\[【]\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]", seg_text)
                                if sm:
                                    seg_scores.append(Decimal(sm.group(1)))
                                elif p_idx == len(inline_parts) - 1 and rubric_joined:
                                    rm = re.search(
                                        rf"第\s*[（(]?\s*{inline_nums[p_idx]}\s*[）)]?\s*问\s*[:：]?\s*(\d+(?:\.\d+)?)\s*分",
                                        rubric_joined,
                                    )
                                    seg_scores.append(Decimal(rm.group(1)) if rm else None)
                                else:
                                    seg_scores.append(None)
                            known_scores = [x for x in seg_scores if x is not None]
                            optional_inline_ok = optional_choice_cue and all(s <= pts + Decimal("0.01") for s in known_scores)
                            if len(known_scores) == len(seg_scores):
                                inline_sum = sum(known_scores, Decimal("0"))
                                if abs(inline_sum - pts) > Decimal("0.01") and not optional_inline_ok:
                                    add_issue(
                                        "warning",
                                        "subpart_score_sum_mismatch",
                                        qid,
                                        "points_value",
                                        f"第 {q_no} 题：题干显式小问分值之和（{inline_sum:g} 分）与本题分值（{pts:g} 分）不一致，请核对。",
                                        q_no,
                                        grp_id,
                                    )
                            elif len(known_scores) >= 2:
                                partial_sum = sum(known_scores, Decimal("0"))
                                if partial_sum > pts + Decimal("0.01") and not optional_inline_ok:
                                    add_issue(
                                        "warning",
                                        "subpart_score_sum_mismatch",
                                        qid,
                                        "points_value",
                                        f"第 {q_no} 题：题干已标注小问分值之和（至少 {partial_sum:g} 分）超过本题分值（{pts:g} 分），请核对。",
                                        q_no,
                                        grp_id,
                                    )

                # Subjective / material question scoring-point consistency check (non-blocking warning)
                if subparts and len(answers) > 1 and len(answers) != len(subparts) and not all(p.get("answers") for p in subparts):
                    add_issue(
                        "warning",
                        "subpart_answer_count_mismatch",
                        qid,
                        "answers",
                        f"第 {q_no} 题：含 {len(subparts)} 个小问，但扁平答案有 {len(answers)} 项，编号无法一一对齐，请核对。",
                        q_no,
                        grp_id,
                    )
                if pts is not None and _is_scoring_check_eligible(q, sec_type):
                    rubric_lines = q.get("rubric") or []
                    if (q.get("qtype") == "writing" or sec_type == "writing") and pts >= 5:
                        if not rubric_lines:
                            add_issue(
                                "warning",
                                "rubric_missing",
                                qid,
                                "rubric",
                                f"第 {q_no} 题：高分写作题（{pts:g} 分）缺少评分要点，请补充或核对局修合回。",
                                q_no,
                                grp_id,
                            )
                        if not answers or not any(str(a).strip() for a in answers):
                            add_issue(
                                "warning",
                                "writing_answer_missing",
                                qid,
                                "answers",
                                f"第 {q_no} 题：高分写作题（{pts:g} 分）缺少参考范文，请补充或核对局修合回。",
                                q_no,
                                grp_id,
                            )
                    if subject_id == "chinese" and not subparts:
                        for field, text in (("rubric", "\n".join(rubric_lines)), ("explanation", q.get("explanation")),
                                            ("answers", "\n".join(answers))):
                            extra = extra_scored_dimension(stem, text, pts)
                            if extra:
                                add_issue("warning", "rubric_scope_mismatch", qid, field,
                                          f"第 {q_no} 题只要求两个方面，评分另列了“{extra}”。请核对设问和分值分配。", q_no, grp_id)
                                break
                    rubric_warn = _check_scoring_text_consistency(
                        expected=pts,
                        stem=stem,
                        answers=answers,
                        explanation=q.get("explanation") or "",
                        rubric=rubric_lines,
                    )
                    if rubric_warn:
                        add_issue("warning", "rubric_score_mismatch", qid, "rubric", f"第 {q_no} 题：{rubric_warn}", q_no, grp_id)
                    elif rubric_lines and pts > 0 and not verified_rubric_scheme(rubric_lines, pts):
                        from backend.to_material import _parse_explicit_rubric_points, extract_explicit_line_score
                        explicit_items = [extract_explicit_line_score(line) for line in rubric_lines]
                        if any(v is not None for v in explicit_items) and _parse_explicit_rubric_points(rubric_lines, pts) is None:
                            add_issue(
                                "warning",
                                "rubric_render_conflict",
                                qid,
                                "rubric",
                                f"第 {q_no} 题：评分要点含显式分值但无法与题分（{pts:g} 分）唯一对齐，渲染将隐藏左侧自动均分以避免双口径冲突。",
                                q_no,
                                grp_id,
                            )
                    for p in subparts:
                        p_pts = p.get("points_value")
                        if p_pts is not None:
                            p_warn = _check_scoring_text_consistency(
                                expected=Decimal(str(p_pts)),
                                stem=p.get("stem") or "",
                                answers=p.get("answers") or [],
                                explanation=p.get("explanation") or "",
                                rubric=p.get("rubric") or [],
                            )
                            if p_warn:
                                add_issue("warning", "rubric_score_mismatch", p["id"], "rubric", f"第 {q_no} 题分问：{p_warn}", q_no, grp_id)

                # Collect metadata for soft whole-paper checks (cross-question leak & choice bias)
                qtype = (q.get("qtype") or "").strip().lower()
                all_questions_meta.append({
                    "q_no": q_no,
                    "id": qid,
                    "sec_id": sec_id,
                    "grp_id": grp_id,
                    "sec_type": sec_type,
                    "qtype": qtype,
                    "has_passage": bool(passage),
                    "practice": not passage and not grp.get("media") and grid_for(q, sec_type, f"{sec_title} {direction}"),
                    "stem": stem,
                    "options": options,
                    "answers": answers,
                    "subparts": subparts,
                    "media": q.get("media") or [],
                    "grp_media": grp.get("media") or [],
                })
                if options and len(answers) == 1 and answers[0].strip().upper() in tuple("ABCDEFGH"):
                    letter = answers[0].strip().upper()
                    sec_choice_letters.append((qid, q_no, letter))
                    choice_stream.append((sec_id, qid, q_no, letter))

        # Non-blocking warning: all >=4 single-choice questions in the same section share the exact same answer letter
        if len(sec_choice_letters) >= 4 and len({ltr for _, _, ltr in sec_choice_letters}) == 1:
            same_letter = sec_choice_letters[0][2]
            flagged_bias_sections.add(sec_id)
            add_issue(
                "warning",
                "choice_answer_bias",
                sec_id,
                "answers",
                f"大题“{sec_title}”共 {len(sec_choice_letters)} 道选择题答案全为 {same_letter}，建议适当打散选项顺序。",
            )

    # Non-blocking warning: >=4 consecutive single-choice questions share the same answer letter
    run_start = 0
    while run_start < len(choice_stream):
        run_end = run_start + 1
        while run_end < len(choice_stream) and choice_stream[run_end][3] == choice_stream[run_start][3]:
            run_end += 1
        run_len = run_end - run_start
        if run_len >= 4:
            first_sec, first_qid, first_no, letter = choice_stream[run_start]
            last_no = choice_stream[run_end - 1][2]
            if first_sec not in flagged_bias_sections:
                add_issue(
                    "warning",
                    "choice_answer_bias",
                    first_qid,
                    "answers",
                    f"第 {first_no}–{last_no} 题连续 {run_len} 道选择题答案均为 {letter}，建议检查答案分布。",
                    first_no,
                )
        run_start = run_end

    # Non-blocking warning: duplicate or near-duplicate (>= 0.65) question stems across the paper
    seen_stems: dict[str, int] = {}
    seen_sigs: list[tuple[int, str, str]] = []  # (q_no, norm_stem, dup_sig)
    for qm in all_questions_meta:
        if _is_passage_blank_placeholder_stem(qm["stem"], qm["sec_type"], bool(qm.get("has_passage"))):
            continue
        norm_stem = _normalize_stem_for_dup(qm["stem"])
        if not norm_stem or len(norm_stem) < 4 or norm_stem.isdigit():
            continue
        dup_sig = _question_dup_signature(qm["stem"], qm["options"])
        if norm_stem in seen_stems:
            first_no = seen_stems[norm_stem]
            add_issue(
                "warning",
                "duplicate_stem",
                qm["id"],
                "stem",
                f"第 {qm['q_no']} 题与第 {first_no} 题题干归一化后完全重复，请核对。",
                qm["q_no"],
                qm["grp_id"],
            )
            continue
        matched_near = None
        # Drill variants deliberately repeat operations. Keep exact matches above.
        if dup_sig and len(norm_stem) >= 6 and not qm["practice"]:
            for prev_no, prev_stem, prev_sig in seen_sigs:
                if abs(len(dup_sig) - len(prev_sig)) > max(len(dup_sig), len(prev_sig)) * 0.55:
                    continue
                sim = stem_similarity(dup_sig, prev_sig)
                if sim >= NEAR_DUP_THRESHOLD:
                    matched_near = (prev_no, sim)
                    break
        if matched_near is not None:
            prev_no, sim = matched_near
            add_issue(
                "warning",
                "duplicate_stem",
                qm["id"],
                "stem",
                f"第 {qm['q_no']} 题与第 {prev_no} 题高度相似（相似度 {int(round(sim * 100))}%），疑似近义重复，请核对。",
                qm["q_no"],
                qm["grp_id"],
            )
        seen_stems[norm_stem] = qm["q_no"]
        seen_sigs.append((qm["q_no"], norm_stem, dup_sig))

    # Non-blocking warning: workload duration calibration check
    meta_minutes = (doc.get("meta") or {}).get("minutes")
    if not (isinstance(meta_minutes, int) and not isinstance(meta_minutes, bool) and 0 < meta_minutes <= 600):
        from backend.print_rules import extract_duration_minutes
        meta_minutes = extract_duration_minutes(str((doc.get("meta") or {}).get("title") or ""))
    if isinstance(meta_minutes, int) and not isinstance(meta_minutes, bool) and 0 < meta_minutes <= 600:
        rec_low, rec_high = estimate_recommended_minutes(doc)
        if meta_minutes < rec_low - 5:
            add_issue(
                "warning",
                "duration_underestimated",
                (doc.get("meta") or {}).get("id") or "paper",
                "minutes",
                f"卷面建议时长 {meta_minutes} 分钟可能偏紧（按题型与字数估算建议约 {rec_low}–{rec_high} 分钟），请核对。",
            )

    # Non-blocking warning: cross-question answer leak detection (06/08/09 patterns)
    seen_leaks: set[tuple[str, str]] = set()

    def _add_leak(qid: str, target_tag: str, msg: str, q_no: int, grp_id: str) -> None:
        key = (qid, target_tag)
        if key in seen_leaks:
            return
        seen_leaks.add(key)
        add_issue("warning", "cross_question_leak", qid, "answers", msg, q_no, grp_id)

    for qm in all_questions_meta:
        q_no = qm["q_no"]
        qid = qm["id"]
        grp_id = qm["grp_id"]
        options = qm["options"]
        answers = [str(a).strip() for a in qm["answers"] if str(a).strip()]
        if not answers and qm["subparts"]:
            answers = [
                str(a).strip()
                for p in qm["subparts"]
                for a in (p.get("answers") or [])
                if str(a).strip()
            ]
        if not answers:
            continue

        is_dictation = bool(_DICTATION_HINT_RE.search(qm["stem"]))

        # 1) Choice question answer text leaked verbatim in another group's passage (06 pattern)
        if options and len(answers) == 1:
            ans_key = answers[0].upper()
            correct_opt = next((o for o in options if str(o.get("key", "")).upper() == ans_key), None)
            if correct_opt:
                c_raw = str(correct_opt.get("text") or "").strip()
                c_norm = _norm_leak_text(c_raw)
                if c_norm and c_norm not in _GENERIC_STOP_ANSWERS and (
                    _cjk_len(c_norm) >= 4 or (len(c_norm) >= 10 and not c_norm.isdigit())
                ):
                    distractor_norms = [
                        _norm_leak_text(o.get("text") or "")
                        for o in options
                        if str(o.get("key", "")).upper() != ans_key
                    ]
                    for p_grp_id, p_sec_id, p_sec_title, p_norm in all_passages:
                        if p_grp_id == grp_id or not p_norm:
                            continue
                        if c_norm in p_norm and not any(d and d in p_norm for d in distractor_norms):
                            _add_leak(
                                qid,
                                f"passage:{p_grp_id}",
                                f"第 {q_no} 题正确选项“{c_raw[:24]}”疑似直接出现在其他大题“{p_sec_title}”材料中，可能存在跨题泄答。",
                                q_no,
                                grp_id,
                            )
            continue

        # 2) Non-choice answer clause leaked verbatim in another group's passage (08/06 patterns)
        for ans in answers:
            if ans.lower() in _GENERIC_STOP_ANSWERS:
                continue
            clauses = [c.strip() for c in re.split(r"[；;。，,\n|]+", ans) if c.strip()]
            # Also check the full answer normalized
            candidates = [ans, *clauses]
            min_cjk = 4 if is_dictation else 5
            if not is_dictation and "writing" in (qm["qtype"], qm["sec_type"]) and _cjk_len(ans) >= 40:
                # A common phrase in a model essay is not an answer key. Keep
                # substantial overlap visible, including entire copied sentences.
                candidates = [ans, *re.split(r"[。！？\n]+", ans), *clauses]
                min_cjk = 16
            for cand in candidates:
                c_norm = _norm_leak_text(cand)
                if not c_norm or c_norm in _GENERIC_STOP_ANSWERS:
                    continue
                if _cjk_len(c_norm) < min_cjk:
                    continue
                for p_grp_id, p_sec_id, p_sec_title, p_norm in all_passages:
                    if p_grp_id == grp_id or not p_norm:
                        continue
                    if c_norm in p_norm:
                        _add_leak(
                            qid,
                            f"passage:{p_grp_id}",
                            f"第 {q_no} 题参考答案“{cand[:28]}”疑似直接出现在其他大题“{p_sec_title}”选段/材料中，可能存在跨题泄答。",
                            q_no,
                            grp_id,
                        )
                        break

        # 3) Chemical/math equation answer appearing in another question's options or answer (09 pattern)
        for ans in answers:
            if not _EQ_HINT_RE.search(ans):
                continue
            eq_norm = _norm_leak_text(ans)
            if len(eq_norm) < 6 or not any(op in eq_norm for op in ("=", "→", "⇌")):
                continue
            for other in all_questions_meta:
                if other["id"] == qid:
                    continue
                matched_opt = False
                for opt in other["options"]:
                    opt_norm = _norm_leak_text(opt.get("text") or "")
                    if opt_norm and (eq_norm == opt_norm or (len(eq_norm) >= 8 and eq_norm in opt_norm)):
                        _add_leak(
                            qid,
                            f"opt:{other['id']}",
                            f"第 {q_no} 题参考答案表达式“{ans[:32]}”直接出现在第 {other['q_no']} 题选项中，可能存在跨题泄答。",
                            q_no,
                            grp_id,
                        )
                        matched_opt = True
                        break
                if matched_opt:
                    continue
                other_answers = [str(a).strip() for a in other["answers"] if str(a).strip()]
                for sp in other["subparts"]:
                    other_answers.extend(str(a).strip() for a in (sp.get("answers") or []) if str(a).strip())
                for o_ans in other_answers:
                    if not _EQ_HINT_RE.search(o_ans):
                        continue
                    o_norm = _norm_leak_text(o_ans)
                    if o_norm and eq_norm == o_norm and other["q_no"] > q_no:
                        _add_leak(
                            qid,
                            f"ans:{other['id']}",
                            f"第 {q_no} 题与第 {other['q_no']} 题参考答案方程式相同（{ans[:32]}），可能存在重复泄答。",
                            q_no,
                            grp_id,
                        )
                        break

    # P1-04: Non-blocking cross-question proper-noun answer keyword leak check (earlier stem leaks later answer).
    _STOP_PROPER = {"正确", "错误", "材料", "经济", "社会", "发展", "历史", "文化", "影响", "原因", "意义", "制度", "政策", "国家", "中国", "作用", "体现", "说明"}
    for i, later in enumerate(all_questions_meta):
        later_answers = [str(a).strip() for a in later["answers"] if str(a).strip()]
        if later["options"] and len(later_answers) == 1:
            ans_key = later_answers[0].upper()
            c_opt = next((o for o in later["options"] if str(o.get("key", "")).upper() == ans_key), None)
            later_tokens = [str(c_opt.get("text") or "").strip()] if c_opt else []
        else:
            later_tokens = [
                tok.strip()
                for ans in later_answers
                # Splitting a long argument at every comma turns incidental
                # names into stand-alone answers. Short keys and lists still count.
                if _cjk_len(ans) <= 32 or _DICTATION_HINT_RE.search(later["stem"])
                for tok in re.split(r"[；;。，,、|\n]+", ans)
                if tok.strip()
            ]
        for tok in later_tokens:
            if tok in _GENERIC_STOP_ANSWERS or tok in _STOP_PROPER:
                continue
            cjk_tok = "".join(_CJK_RUN_RE.findall(tok))
            if not (3 <= len(cjk_tok) <= 8) or cjk_tok != re.sub(r"[\s。，,；;：:、！？!?.]+", "", tok):
                continue
            for earlier in all_questions_meta[:i]:
                if earlier["grp_id"] == later["grp_id"]:
                    continue
                if cjk_tok in (earlier["stem"] or ""):
                    _add_leak(
                        earlier["id"],
                        f"later_kw:{later['id']}:{cjk_tok}",
                        f"第 {earlier['q_no']} 题题干直接包含第 {later['q_no']} 题答案关键词“{cjk_tok}”，可能存在跨题泄答。",
                        earlier["q_no"],
                        earlier["grp_id"],
                    )

    # P1-04/P1-07: Non-blocking reading frequency check (quoted AND unquoted frequency assertions).
    _FREQ_CLAIM_RE = re.compile(r"(?:两|三|多|几|反复)[次处遍][^。！？\n]{0,16}?[“\"「]([^”\"」]{1,8})[”\"」]")
    _UNQUOTED_FREQ_RE = re.compile(r"(?:多次|反复|屡次|两次|三次)(?:写到|提到|出现|描绘|刻画|提及)")
    raw_passage_by_grp: dict[str, str] = {
        grp["id"]: (grp.get("passage_body") or "")
        for sec in doc.get("sections", [])
        for grp in sec.get("groups", [])
        if (grp.get("passage_body") or "").strip()
    }
    for qm in all_questions_meta:
        raw_p = raw_passage_by_grp.get(qm["grp_id"])
        if not raw_p:
            continue
        paras = [ln.strip() for ln in re.split(r"\n+", raw_p) if ln.strip()]
        stem_str = qm["stem"] or ""
        matched_quoted = False
        for m in _FREQ_CLAIM_RE.finditer(stem_str):
            matched_quoted = True
            kw = m.group(1).strip()
            if not kw:
                continue
            hit_paras = sum(1 for p in paras if kw in p)
            if hit_paras < 2:
                add_issue(
                    "warning",
                    "reading_frequency_mismatch",
                    qm["id"],
                    "stem",
                    f"第 {qm['q_no']} 题设问提及多次/两次出现“{kw}”，但原文仅在 {hit_paras} 个自然段中找到该词，请核对原文依据。",
                    qm["q_no"],
                    qm["grp_id"],
                )
        if not matched_quoted and _UNQUOTED_FREQ_RE.search(stem_str):
            add_issue(
                "warning",
                "reading_frequency_mismatch",
                qm["id"],
                "stem",
                f"第 {qm['q_no']} 题设问含“多次写到/反复出现”等频次断言，请复核原文实际出现段数（避免伪频次前提）。",
                qm["q_no"],
                qm["grp_id"],
            )

    # P1-05: Non-blocking essay vs modern reading topic/imagery overlap soft check.
    reading_focus_parts: list[str] = []
    for sec in doc.get("sections", []):
        st = (sec.get("section_type") or "").lower()
        if st == "reading" or "现代文" in (sec.get("title") or ""):
            for grp in sec.get("groups", []):
                pb = (grp.get("passage_body") or "").strip()
                if pb:
                    p_lines = [ln.strip() for ln in pb.splitlines() if ln.strip()]
                    if p_lines:
                        reading_focus_parts.append(p_lines[0])
                        reading_focus_parts.append(p_lines[-1])
                for rq in grp.get("questions", []):
                    reading_focus_parts.append(rq.get("stem") or "")
    reading_focus_text = "\n".join(reading_focus_parts)
    if reading_focus_text:
        _ESSAY_TOPIC_RE = re.compile(r"(?:以|围绕|就)\s*[“\"「《]([^”\"」》]{1,6})[”\"」》]\s*(?:为|作)(?:话题|题目|题|主题)")
        for qm in all_questions_meta:
            if qm["sec_type"] == "writing" or qm["qtype"] == "writing":
                for tm in _ESSAY_TOPIC_RE.finditer(qm["stem"] or ""):
                    topic = tm.group(1).strip()
                    if topic and topic in reading_focus_text:
                        add_issue(
                            "warning",
                            "essay_reading_theme_overlap",
                            qm["id"],
                            "stem",
                            f"第 {qm['q_no']} 题作文话题“{topic}”直接出现在同卷现代文阅读标题/尾段/题干中，建议更换独立题材避免剧透阅读主旨。",
                            qm["q_no"],
                            qm["grp_id"],
                        )

    # P1-10: Non-blocking physics light-rope direction conflict soft check (P2-06: strict same-clause matching).
    for qm in all_questions_meta:
        q_stem = qm["stem"] or ""
        if "绳" not in q_stem:
            continue
        # Parse explicit relative positions across the stem (e.g. "A在右、B在左")
        a_right = bool(re.search(r"(?<![A-Za-z])A\s*在\s*右|(?<![A-Za-z])B\s*在\s*左", q_stem))
        a_left = bool(re.search(r"(?<![A-Za-z])A\s*在\s*左|(?<![A-Za-z])B\s*在\s*右", q_stem))
        b_right = bool(re.search(r"(?<![A-Za-z])B\s*在\s*右|(?<![A-Za-z])A\s*在\s*左", q_stem))
        b_left = bool(re.search(r"(?<![A-Za-z])B\s*在\s*左|(?<![A-Za-z])A\s*在\s*右", q_stem))
        clauses = [c.strip() for c in re.split(r"[，,；;。！？!?]+", q_stem) if c.strip()]
        conflict = False
        for cl in clauses:
            pull_a_left = bool(re.search(r"向左(?:拉|拽|施力作用?于)\s*A(?![A-Za-z])", cl))
            pull_a_right = bool(re.search(r"向右(?:拉|拽|施力作用?于)\s*A(?![A-Za-z])", cl))
            pull_b_left = bool(re.search(r"向左(?:拉|拽|施力作用?于)\s*B(?![A-Za-z])", cl))
            pull_b_right = bool(re.search(r"向右(?:拉|拽|施力作用?于)\s*B(?![A-Za-z])", cl))
            if (a_right and not a_left and pull_a_left) or (a_left and not a_right and pull_a_right):
                conflict = True
                break
            if (b_right and not b_left and pull_b_left) or (b_left and not b_right and pull_b_right):
                conflict = True
                break
        if conflict:
            add_issue(
                "warning",
                "physics_rope_direction",
                qm["id"],
                "stem",
                f"第 {qm['q_no']} 题疑似轻绳连接体牵引方向与物块左右位置冲突（轻绳只能拉不能推），请核对物理可行性。",
                qm["q_no"],
                qm["grp_id"],
            )

    # Dangling figure & table reference checks (respecting explicit negation like "无须配图").
    from backend.quality.media import (
        _has_bound_table,
        _stem_requires_diagram,
        _stem_requires_table,
    )
    for qm in all_questions_meta:
        sub_text = " ".join(str(sp.get("stem") or "") for sp in (qm.get("subparts") or []))
        q_text = f"{qm.get('stem') or ''}\n{sub_text}".strip()
        raw_p = raw_passage_by_grp.get(qm["grp_id"], "")
        media = [*(qm.get("media") or []), *(qm.get("grp_media") or [])]
        for part in qm.get("subparts") or []:
            media.extend(part.get("media") or [])
        has_img = any(
            m.get("type") == "image" and m.get("asset_id")
            and not str(m.get("alt") or "").lstrip().startswith("【教师解析图】")
            and (has_asset is None or has_asset(m["asset_id"]))
            for m in media
        )
        if not has_img and (_stem_requires_diagram(q_text, raw_p) or _stem_requires_diagram(raw_p, q_text)):
            add_issue(
                "warning",
                "dangling_figure_ref",
                qm["id"],
                "media",
                f"第 {qm['q_no']} 题提及图示/时间轴/下图，但本题与共享材料均未附图片，请补图或改为纯文字情境。",
                qm["q_no"],
                qm["grp_id"],
            )
        q_shim = {"stem": qm.get("stem") or "", "subparts": qm.get("subparts") or [], "media": qm.get("media") or []}
        g_shim = {"passage_body": raw_p, "media": qm.get("grp_media") or []}
        if (_stem_requires_table(q_text) or _stem_requires_table(raw_p)) and not _has_bound_table(q_shim, g_shim):
            add_issue(
                "warning",
                "dangling_table_ref",
                qm["id"],
                "media",
                f"第 {qm['q_no']} 题提及表格/如下表，但本题与共享材料均未附表格数据，请补表或改写。",
                qm["q_no"],
                qm["grp_id"],
            )

    # Classical Chinese sentence-break punctuation leak check (warning).
    _BREAK_PUNCT_RE = re.compile(r"[，。；、！？：]")
    for qm in all_questions_meta:
        stem_str = qm.get("stem") or ""
        if "断句" not in stem_str:
            continue
        opts = qm.get("options") or []
        sample_opt = next((str(o.get("text") or "") for o in opts if "/" in str(o.get("text") or "")), "")
        if not sample_opt:
            continue
        raw_p = raw_passage_by_grp.get(qm["grp_id"], "")
        if not raw_p:
            continue
        plain_chars = re.sub(r"[\s/，。；、！？：:“”‘’《》〈〉（）()\"'·—…]+", "", sample_opt)
        if len(plain_chars) < 6:
            continue
        gap = r"[\s，。；、！？：:“”‘’《》〈〉（）()\"'·—…]*"
        pat = re.compile(gap.join(re.escape(ch) for ch in plain_chars))
        m_span = pat.search(raw_p)
        if m_span and _BREAK_PUNCT_RE.search(m_span.group(0)):
            add_issue(
                "warning",
                "classical_punctuation_leak",
                qm["id"],
                "passage_body",
                f"第 {qm['q_no']} 题文言断句目标句在原文中仍带标点，可能泄答，请去掉目标句标点。",
                qm["q_no"],
                qm["grp_id"],
            )

    # English essay scaffold missing check (deterministic single-question P1 warning)
    subject_id = str((doc.get("meta") or {}).get("subject_id") or "").strip().lower()
    for qm in all_questions_meta:
        if qm["sec_type"] != "writing" and qm["qtype"] != "writing":
            continue
        raw_p = raw_passage_by_grp.get(qm["grp_id"], "")
        if subject_id == "english" or re.search(r"英语|英文|笔友|词数\s*\d+|words", qm["stem"], re.I):
            if has_missing_english_essay_scaffold(qm["stem"], raw_p):
                add_issue(
                    "warning",
                    "essay_scaffold_missing",
                    qm["id"],
                    "stem",
                    f"第 {qm['q_no']} 题作文题干声明「开头/结尾已给出」，但题干中未包含实际英文开头句（脚手架缺失），请补全英文开头句或删去该表述。",
                    qm["q_no"],
                    qm["grp_id"],
                )

    # Declared total score vs computed total score mismatch check (title + section declarations)
    meta_title = str((doc.get("meta") or {}).get("title") or "")
    m_declared = (
        re.search(r"(?:满分|总分|卷面总分)\s*(\d+(?:\.\d+)?)\s*分", meta_title)
        or re.search(r"\d+\s*分钟\s*[，,、/·\s]*(\d+(?:\.\d+)?)\s*分", meta_title)
    )
    paper_total_mismatch = False
    if m_declared and total_score > 0:
        declared_total = Decimal(m_declared.group(1))
        if declared_total >= 5 and abs(declared_total - total_score) > Decimal("0.01"):
            paper_total_mismatch = True
            add_issue(
                "warning",
                "declared_total_score_mismatch",
                "paper",
                "total_score",
                f"卷头声明满分 {declared_total:g} 分，但全卷实算总分为 {total_score:g} 分，相差 {abs(declared_total - total_score):g} 分，请核对。",
            )
    if not paper_total_mismatch:
        _sec_total_re = re.compile(r"(?:共(?:计)?|合计|满分(?:为)?|总分(?:为)?)\s*(\d+(?:\.\d+)?)\s*分(?![钟秒米])")
        for sec in doc.get("sections", []):
            sec_dir = str(sec.get("student_direction") or "")
            m_sec = _sec_total_re.search(sec_dir)
            if not m_sec:
                continue
            sec_declared = Decimal(m_sec.group(1))
            if sec_declared < 2:
                continue
            sec_actual = Decimal("0")
            for grp in sec.get("groups", []):
                for q in grp.get("questions", []):
                    q_pts, _ = effective_question_score(q, sec)
                    if q_pts is not None:
                        sec_actual += q_pts
            if sec_actual > 0 and abs(sec_declared - sec_actual) > Decimal("0.01"):
                sec_title = str(sec.get("title") or "大题")
                loss_hint = "（存在未归位原文，疑似解析丢题）" if doc.get("unparsed_blocks") else ""
                add_issue(
                    "warning",
                    "declared_total_score_mismatch",
                    "paper",
                    "total_score",
                    f"大题“{sec_title}”说明声明共 {sec_declared:g} 分，但实算为 {sec_actual:g} 分{loss_hint}，请核对。",
                )
                break

    errors = [i for i in issues if i["level"] == "error"]
    warnings = [i for i in issues if i["level"] == "warning"]
    return {
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
        "question_count": q_no,
        "total_score": _num(total_score),
    }
