"""Assembly for structured."""
from __future__ import annotations

import re
from backend.domain.slots import cloze_collision, direction_for, exceeds_limit, resolve
from backend.figures.construction import right_triangle_from_text
from backend.figures.normalize import canonical_kind
from backend.generation.fields import field
from backend.generation.illustrations import _synthesize_stats_diagram_from_passage
from backend.generation.json_repair import _loads_json_tolerant
from backend.generation.lint import (
    _EN_TENSE_NAME_RE,
    _TENSE_NAME_RE,
    equation_warning,
    lint_student_question,
    repeated_boundary,
)
from backend.generation.normalize import (
    _auto_blank_cloze_passage,
    _estimate_unpack_minutes,
    _fmt_points,
    _infer_subjective_question_points,
    _parse_rubric_items,
    _sanitize_paper_title,
    _strip_classical_break_punctuation,
    _strip_passage_wrappers,
    _unambiguous_rubric_sum,
)
from backend.generation.options import _format_stem_preserving_subparts, prepare_paper_choices
from backend.generation.prompts import _SECTION_TYPE_LABELS
from backend.generation.requirements import extract_teacher_requirement
from backend.docx_helpers import unescape_literal_newlines
from backend.text_parser import KNOWN_SECTION_TYPES


_FUNCTION_DIAGRAM_KINDS = frozenset({"function", "plot", "parabola", "quadratic", "curve"})
_FUNCTION_FIG_REF_RE = re.compile(
    r"如图|图\s*[0-9一二三四五]|下图|上图|左图|右图|图象|图像|坐标系|曲线|抛物线"
)


def assemble(raw, limits=None, *, render_diagram, raw_requirement="", save_asset=None):
    try:
        data = _loads_json_tolerant(raw)
        if data.get("clarify"):
            return {"clarify": field(data["clarify"])}
        sections = data.get("sections")
        if not isinstance(sections, list):
            raise ValueError
        warnings = []
        truncate_count = None
        if isinstance(limits, dict) and limits.get("truncate_count") is True:
            c_lim = limits.get("count")
            if type(c_lim) is int and c_lim > 0:
                truncate_count = c_lim
        if truncate_count is not None:
            orig_total = sum(len(s.get("questions") or []) for s in sections if isinstance(s, dict) and isinstance(s.get("questions"), list))
            if orig_total > truncate_count:
                kept_sections = []
                remaining = truncate_count
                for s in sections:
                    if not isinstance(s, dict) or not isinstance(s.get("questions"), list):
                        continue
                    qs = s["questions"]
                    if remaining <= 0:
                        break
                    if len(qs) <= remaining:
                        kept_sections.append(s)
                        remaining -= len(qs)
                    else:
                        trimmed = dict(s)
                        trimmed["questions"] = qs[:remaining]
                        kept_sections.append(trimmed)
                        remaining = 0
                sections = kept_sections
                warnings.append(f"补题要求 {truncate_count} 题，AI 实际输出 {orig_total} 题，已按目标数量自动截断保留前 {truncate_count} 题。")
        first_section_name = ""
        for sec in sections:
            if isinstance(sec, dict):
                candidate = field(sec.get("name"))
                if candidate:
                    first_section_name = candidate
                    break
        raw_req = extract_teacher_requirement(raw_requirement) if raw_requirement else ""
        title = _sanitize_paper_title(field(data.get("title")), first_section_name, raw_req, sections)
        lines = ["标题：" + title]
        target = data.get("target")
        if not isinstance(target, dict):
            target = {}
        if title:
            for m in _TENSE_NAME_RE.finditer(title):
                if m.group(0) not in raw_req:
                    warnings.append(f"卷头标题“{title}”直接点名“{m.group(0)}”，隐性诊断建议改用中性主题标题。")
                    break
            else:
                for m in _EN_TENSE_NAME_RE.finditer(title):
                    if m.group(0).lower() not in raw_req.lower():
                        warnings.append(f"卷头标题“{title}”含英文语法点名“{m.group(0)}”，隐性诊断建议改用中性主题标题。")
                        break
        number = 0
        score = 0.0
        has_confirmed_score = isinstance(limits, dict) and any(
            isinstance(limits.get(k), (int, float)) and not isinstance(limits.get(k), bool) and limits.get(k) > 0
            for k in ("points", "score")
        )
        raw_target_pts = target.get("points")
        target_pts_num = (
            float(raw_target_pts)
            if isinstance(raw_target_pts, (int, float)) and not isinstance(raw_target_pts, bool) and raw_target_pts > 0
            else None
        )
        raw_paper_total = 0.0
        for _sec in sections:
            if not isinstance(_sec, dict):
                continue
            _qs = _sec.get("questions")
            if not isinstance(_qs, list):
                continue
            _sp = _sec.get("points")
            _sp_num = float(1 if _sp is None or _sp == "" else _sp)
            for _q in _qs:
                if not isinstance(_q, dict):
                    continue
                _qp = _q.get("points")
                if _qp not in (None, ""):
                    try:
                        _qf = float(_qp)
                        if _qf > 0:
                            raw_paper_total += _qf
                            continue
                    except (TypeError, ValueError):
                        pass
                raw_paper_total += _sp_num
        _MERGEABLE_GROUP_TYPES = {"reading", "short_answer", "task_reading", "general"}
        _PASSAGE_LABEL_RE = re.compile(
            r"^(?P<base>.+?)(?:\s*[（(]\s*(?P<tag>[A-Ea-e]篇?|第?[一二三四五1-5]篇|材料[一二三四五1-5]|[一二三四五]|(?:文学类|实用类|非连续性|古诗词|文言文)[^）)]*)\s*[）)]|\s+(?P<tag2>[A-Ea-e]篇|材料[一二三四五1-5]))\s*$"
        )
        prev_section_group_key = None
        prev_section_base_pts: float | None = None
        for section in sections:
            if not isinstance(section, dict):
                raise ValueError
            kind = section.get("type", "general")
            if not isinstance(kind, str) or kind not in KNOWN_SECTION_TYPES:
                kind = "general"
            points = section.get("points")
            if points is None or points == "":
                points = 1
            sec_name = field(section.get("name")) or _SECTION_TYPE_LABELS.get(kind, "综合")
            sec_instr = field(section.get("instruction"))
            questions = section.get("questions")
            if not isinstance(questions, list):
                raise ValueError
            sec_points_num = float(points)
            # Calibrate single-question subjective/writing section when explicit rubric sum exceeds section.points.
            if (
                kind in {"writing", "short_answer", "task_reading", "solution", "calculation", "general"}
                and len(questions) == 1
                and isinstance(questions[0], dict)
                and questions[0].get("points") in (None, "")
            ):
                single_rubric_items = _parse_rubric_items(questions[0].get("rubric"))
                single_r_sum = _unambiguous_rubric_sum(single_rubric_items)
                if single_r_sum is not None and single_r_sum > sec_points_num + 0.001:
                    adjusted_total = raw_paper_total + (single_r_sum - sec_points_num)
                    closer_to_target = (
                        target_pts_num is not None
                        and abs(adjusted_total - target_pts_num) < abs(raw_paper_total - target_pts_num) - 0.001
                    )
                    if not has_confirmed_score or closer_to_target:
                        old_pts = sec_points_num
                        sec_points_num = single_r_sum
                        raw_paper_total = adjusted_total
                        points = _fmt_points(single_r_sum)
                        warnings.append(
                            f"大题“{sec_name}”原分值 {_fmt_points(old_pts)} 分低于评分要点显式合计 {_fmt_points(single_r_sum)} 分，已自动校准为 {_fmt_points(single_r_sum)} 分，请核对。"
                        )
            label_match = _PASSAGE_LABEL_RE.match(sec_name)
            base_sec_name = label_match.group("base").strip() if label_match else sec_name
            passage_tag = ((label_match.group("tag") or label_match.group("tag2") or "").strip()) if label_match else ""
            cur_group_key = (kind, base_sec_name) if kind in _MERGEABLE_GROUP_TYPES else None
            is_merged_continuation = (
                cur_group_key is not None
                and prev_section_group_key == cur_group_key
                and bool(section.get("passage"))
            )
            merged_points_override = (
                is_merged_continuation
                and prev_section_base_pts is not None
                and abs(sec_points_num - prev_section_base_pts) > 0.001
            )
            slots = resolve(_strip_passage_wrappers(section.get("passage") or ""), questions, number + 1, kind)
            warnings.extend(f"大题“{sec_name}”：{msg}。" for msg in slots.errors)
            calibrated = direction_for(kind, sec_instr, questions, slots, number + 1)
            if calibrated != sec_instr and not (kind == "grammar" and re.search("每空(?:只|仅)?(?:填|限填|填入|限)?(?:一|1)(?:个)?(?:单)?词", raw_req)):
                sec_instr = calibrated
                warnings.append(f"大题“{sec_name}”作答说明已按题目与空位校正，请核对。")
            if not is_merged_continuation:
                emit_sec_name = base_sec_name if (label_match and kind in _MERGEABLE_GROUP_TYPES) else sec_name
                lines.append("大题：" + emit_sec_name + " | " + _SECTION_TYPE_LABELS.get(kind, kind) + " | " + field(points))
                if sec_instr:
                    lines.append("说明：" + sec_instr)
                prev_section_base_pts = sec_points_num if bool(section.get("passage")) else None
            prev_section_group_key = cur_group_key if bool(section.get("passage")) else None
            passage_text = slots.body
            if passage_text and passage_tag and not re.match(rf"^(?:{re.escape(passage_tag)}|Passage\s+[A-E]|[A-E]\s*[:：.])", passage_text, re.I):
                passage_text = f"{passage_tag}\n{passage_text}"
            if kind == "cloze" and passage_text and questions:
                passage_text, cloze_notes = _auto_blank_cloze_passage(passage_text, questions, sec_name, first=number + 1)
                warnings.extend(cloze_notes)
            if passage_text and questions:
                passage_text, break_notes = _strip_classical_break_punctuation(passage_text, questions, sec_name)
                warnings.extend(break_notes)
            raw_sec_diag = section.get("diagram")
            has_any_q_diag = any(isinstance(q, dict) and q.get("diagram") not in (None, "") for q in questions)
            synthesized_diag_note = ""
            if (raw_sec_diag is None or raw_sec_diag == "") and not has_any_q_diag and passage_text:
                sec_stems_preview = "\n".join(field(q.get("stem")) for q in questions if isinstance(q, dict))
                syn_spec, cleaned_passage = _synthesize_stats_diagram_from_passage(passage_text, sec_stems_preview)
                if syn_spec is not None:
                    raw_sec_diag = syn_spec
                    synthesized_diag_note = f"大题“{sec_name}”材料引用图表但缺 diagram，已自动合成{syn_spec['kind']}统计图。"
            bank = section.get("word_bank")
            if kind == "word_bank" and passage_text and isinstance(bank, list) and bank:
                if not re.match(r"^(备选词|方框选词|选词|word bank)", passage_text, re.I):
                    lines.append("备选词：" + " | ".join(field(item) for item in bank))
            passage_position = len(lines)
            sec_diagram_item = None
            has_sec_passage_img = False
            if raw_sec_diag is not None and raw_sec_diag != "":
                sec_stems = "\n".join(
                    [passage_text] + [field(q.get("stem")) for q in questions if isinstance(q, dict)]
                ).strip()
                sec_answers = [
                    part
                    for q in questions
                    if isinstance(q, dict)
                    for part in field(q.get("answer")).split("|")
                    if part
                ]
                sec_imgs, sec_notes = render_diagram(
                    raw_sec_diag,
                    alt=f"{sec_name}配图",
                    stem=sec_stems,
                    answers=sec_answers,
                    save_asset=save_asset,
                    label=f"大题“{sec_name}”配图",
                )
                warnings.extend(sec_notes)
                if sec_imgs:
                    if passage_text:
                        for s_aid, s_alt in sec_imgs:
                            lines.append(f"图：{s_aid} | {s_alt}")
                        has_sec_passage_img = True
                    else:
                        sec_diagram_item = sec_imgs
            if synthesized_diag_note and has_sec_passage_img:
                warnings.append(synthesized_diag_note)
                passage_text = cleaned_passage
            if passage_text:
                lines[passage_position:passage_position] = ["材料：", passage_text, "材料结束"]
            # Detect exact section-total-in-section.points mistake when model wrote explicit per-question rubrics.
            inferred_q_points: dict[int, float] = {}
            if (
                kind in {"short_answer", "task_reading", "solution", "calculation", "general"}
                and len(questions) >= 2
                and all(isinstance(q, dict) and q.get("points") in (None, "") for q in questions)
            ):
                rubric_sums = [_unambiguous_rubric_sum(_parse_rubric_items(q.get("rubric"))) for q in questions]
                if all(v is not None for v in rubric_sums) and abs(sum(rubric_sums) - sec_points_num) < 0.001:
                    inferred_q_points = {idx: float(val) for idx, val in enumerate(rubric_sums)}
                    warnings.append(
                        f"大题“{sec_name}”疑似将大题总分 {_fmt_points(sec_points_num)} 分填入 section.points，已按各小问评分要点自动拆分分值，请核对。"
                    )
            # Fallback calibration: when paper total < target.points, infer missing subjective q.points
            # only if candidate_pts > sec_points and adjusted total strictly moves closer to target.points.
            if target_pts_num is not None and raw_paper_total < target_pts_num - 0.001:
                for q_idx, q in enumerate(questions):
                    if (
                        not isinstance(q, dict)
                        or q.get("options")
                        or q.get("points") not in (None, "")
                        or q_idx in inferred_q_points
                    ):
                        continue
                    cand_pts = _infer_subjective_question_points(q)
                    if cand_pts is None or cand_pts <= sec_points_num + 0.001:
                        continue
                    adjusted_total = raw_paper_total + (cand_pts - sec_points_num)
                    if abs(adjusted_total - target_pts_num) < abs(raw_paper_total - target_pts_num) - 0.001:
                        inferred_q_points[q_idx] = cand_pts
                        raw_paper_total = adjusted_total
                        warnings.append(
                            f"大题“{sec_name}”第 {q_idx + 1} 题缺少显式分值，已按采分点合计自动校准为 {_fmt_points(cand_pts)} 分，请核对。"
                        )
            reconciled_meta = prepare_paper_choices(
                questions, kind, number, warnings,
                balance=not (isinstance(limits, dict) and limits.get("fragment") is True),
            )

            for q_idx, q in enumerate(questions):
                number += 1
                raw_q_pts = q.get("points")
                q_pts: float | None = None
                if raw_q_pts not in (None, ""):
                    try:
                        cand = float(raw_q_pts)
                        if cand > 0:
                            q_pts = cand
                    except (TypeError, ValueError):
                        q_pts = None
                elif q_idx in inferred_q_points:
                    q_pts = inferred_q_points[q_idx]
                elif merged_points_override:
                    q_pts = sec_points_num
                effective_pts = q_pts if q_pts is not None else sec_points_num
                score += effective_pts
                allow_subparts = kind not in {"choice", "true_false", "cloze", "grammar", "word_bank", "writing"}
                q_stem = _format_stem_preserving_subparts(q["stem"], allow_subparts=allow_subparts)
                q_stem = re.sub(r"^\s*\d{1,3}\s*[.．、]\s*", "", q_stem)
                q_answer = field(q.get("answer"))
                q_expl = field(q.get("explanation"))
                if not q_answer:
                    warnings.append(f"第 {number} 题缺答案。")
                elif not q.get("options") and exceeds_limit(
                    kind, sec_name, sec_instr, q_stem, q_answer.split("|"), slots.entries.get(q_idx)
                ):
                    warnings.append(f"第 {number} 题的答案词数超过空格数，请核对作答要求。")
                if kind == "cloze" and cloze_collision(passage_text, slots.entries.get(q_idx), q):
                    warnings.append(f"第 {number} 题代回短文后冠词重复，请核对答案键。")
                if not q.get("options"):
                    if repeated_boundary(q_stem, q_answer):
                        warnings.append(f"第 {number} 题答案末尾与空后单词重复，请核对。")
                    issue = equation_warning(sec_name + "：" + q_stem, q_answer)
                    if issue:
                        warnings.append(f"第 {number} 题请核对，{issue}。")
                raw_q_diag = q.get("diagram")
                q_imgs: list[tuple[str, str]] = []
                has_shared_img = bool(sec_diagram_item is not None or has_sec_passage_img)
                if raw_q_diag is not None and raw_q_diag != "":
                    diag_kind = (
                        canonical_kind(raw_q_diag)
                        if isinstance(raw_q_diag, dict)
                        else ""
                    )
                    if diag_kind in _FUNCTION_DIAGRAM_KINDS:
                        sub_texts = [
                            str(sp.get("stem") or sp.get("text") or "") if isinstance(sp, dict) else str(sp or "")
                            for sp in (q.get("subparts") or [])
                        ]
                        ref_context = "\n".join([passage_text, q_stem, *sub_texts])
                        if not _FUNCTION_FIG_REF_RE.search(ref_context):
                            warnings.append(
                                f"第 {number} 题题干及所属材料未提及配图或函数图象，已自动跳过未要求的函数图以避免超定义域误导或泄答。"
                            )
                            raw_q_diag = None
                if raw_q_diag is not None and raw_q_diag != "":
                    q_imgs, q_notes = render_diagram(
                        raw_q_diag,
                        alt=f"第 {number} 题配图",
                        stem=q_stem,
                        answers=[part for part in q_answer.split("|") if part],
                        save_asset=save_asset,
                        label=f"第 {number} 题配图",
                    )
                    warnings.extend(q_notes)
                    if not q_imgs and not has_shared_img:
                        # A reconstructed diagram is evidence only for its own known points.
                        # Never erase a required figure reference just because rendering failed.
                        if re.match(r"^如图(?:所示)?[，,、]", q_stem) and not q.get("subparts"):
                            geometry = right_triangle_from_text(q_stem)
                            if geometry and not re.search(r"[D-Z]|阴影|图中|图上|看图|读图", q_stem.replace("Rt", "")):
                                q_stem = re.sub(r"^如图(?:所示)?[，,、]\s*", "", q_stem)
                        warnings.append(f"第 {number} 题配图未保存，请核对题面是否可独立作答。")
                warnings.extend(lint_student_question(number, q_stem, kind, sec_instr))
                lines.append(f"{number}. " + q_stem)
                raw_subparts = q.get("subparts")
                if isinstance(raw_subparts, list) and raw_subparts and allow_subparts:
                    for sp_idx, sp in enumerate(raw_subparts, 1):
                        if isinstance(sp, dict):
                            sp_text = unescape_literal_newlines(str(sp.get("stem") or sp.get("text") or "")).strip()
                            sp_pts = sp.get("points") if sp.get("points") not in (None, "") else sp.get("points_value")
                        else:
                            sp_text = unescape_literal_newlines(str(sp or "")).strip()
                            sp_pts = None
                        if not sp_text:
                            continue
                        sp_text = re.sub(r"^\s*[（(]\s*\d{1,2}\s*[）)]\s*", "", sp_text)
                        pts_suffix = f"（{_fmt_points(float(sp_pts))}分）" if sp_pts not in (None, "") and not re.search(r"[（(]\s*\d+(?:\.\d+)?\s*分\s*[）)]\s*$", sp_text) else ""
                        lines.append(f"({sp_idx}) {sp_text}{pts_suffix}")
                if q_pts is not None:
                    lines.append("分值：" + _fmt_points(q_pts))
                if sec_diagram_item is not None:
                    for s_aid, s_alt in sec_diagram_item:
                        lines.append(f"图：{s_aid} | {s_alt}")
                    sec_diagram_item = None
                for q_aid, q_alt in q_imgs:
                    lines.append(f"图：{q_aid} | {q_alt}")
                options = q.get("options") or []
                if not isinstance(options, list) or len(options) > 8:
                    raise ValueError
                from backend.print_rules import is_binary_tf_options, map_tf_answer_from_options
                if kind == "true_false" or is_binary_tf_options(options):
                    if is_binary_tf_options(options):
                        q_answer = "|".join(map_tf_answer_from_options(a, options) for a in q_answer.split("|")) if q_answer else ""
                    options = []
                for i, option in enumerate(options):
                    lines.append(chr(65 + i) + ". " + field(option))
                _, _, conflict_extra = reconciled_meta.get(q_idx, ("", [], []))
                if conflict_extra:
                    for ck, ct in conflict_extra:
                        lines.append(f"{ck}. {field(ct)}")
                lines.extend(["答案：" + q_answer, "解析：" + q_expl])
                rubric_items = _parse_rubric_items(q.get("rubric"))
                if rubric_items:
                    lines.append("评分：" + "；".join(rubric_items))
                elif kind == "writing":
                    warnings.append(f"第 {number} 题写作题缺少教师版评分要点（rubric）。")
            if section.get("passage"):
                lines.append("组结束")
        if number:
            minutes = target.get("minutes")
            if not (type(minutes) is int and 0 < minutes <= 600) and raw_req:
                from backend.print_rules import extract_duration_minutes
                minutes = extract_duration_minutes(raw_req)
            if not (type(minutes) is int and 0 < minutes <= 600):
                minutes = _estimate_unpack_minutes(sections)
            if type(minutes) is int and 0 < minutes <= 600:
                from backend.print_rules import extract_duration_minutes
                head_end = next((idx for idx, ln in enumerate(lines) if ln.startswith("大题：")), len(lines))
                if extract_duration_minutes("\n".join(lines[:head_end])) is None:
                    insert_at = 1 if lines and lines[0].startswith("标题：") else 0
                    lines.insert(insert_at, f"时长：{minutes} 分钟")
            result = {"text": "\n".join(lines)}
            prior = limits.get("priorPassages") if isinstance(limits, dict) else None
            if isinstance(prior, str) and prior and limits.get("fragment") is True:
                from backend.quality.vocabulary import vocabulary_leaks
                from backend.text_parser import parse_paste_text

                draft = parse_paste_text(result["text"], subject_id="english")["draft"]
                hits = vocabulary_leaks(draft, prior)
                if hits:
                    result["vocabulary_retry_eligible"] = all(
                        re.search("拼写|首字母", str(s.get("title") or ""))
                        and s.get("section_type") != "word_bank" for s in draft["sections"]
                    )
                    result["vocabulary_leaks"] = sorted({w for h in hits for w in (h.target, h.source)})
            for key, actual, unit in (("count", number, "题"), ("points", score, "分")):
                requested = target.get(key)
                confirmed = limits.get(key) if isinstance(limits, dict) else None
                if type(confirmed) is int and confirmed > 0:
                    requested = confirmed
                if isinstance(requested, (int, float)) and requested > 0 and abs(requested - actual) > 0.001:
                    warnings.append(f"目标为 {requested:g} {unit}，实际为 {actual:g} {unit}。")
            result["minutes"] = minutes
            # Soft workload sanity warning (non-blocking).
            essay_words = 0
            subj_pts = 0.0
            for s in sections:
                if not isinstance(s, dict):
                    continue
                st = str(s.get("type") or "general").lower()
                sp = float(s.get("points") or 0)
                for q in s.get("questions") or []:
                    if not isinstance(q, dict):
                        continue
                    qp = float(q["points"]) if q.get("points") not in (None, "") else sp
                    qstem = str(q.get("stem") or "")
                    if st == "writing":
                        wm = re.findall(r"(\d{1,4})\s*(?:个?单词|词|words?|字)", qstem, re.I)
                        if wm:
                            essay_words = max(essay_words, max(int(v) for v in wm))
                    elif st in ("reading", "short_answer", "solution", "calculation", "task_reading") and not q.get("options"):
                        subj_pts += qp
            est_low = (max(25.0, essay_words / 20.0) if essay_words >= 400 else 0.0) + subj_pts * 0.95
            if est_low >= 30 and minutes < int(round(est_low / 5.0) * 5) - 5:
                rec_low = int(round(est_low / 5.0) * 5)
                warnings.append(f"建议时长 {minutes} 分钟可能偏紧（按题量与字数估算至少约 {rec_low}–{rec_low + 10} 分钟），请核对。")
            if warnings:
                result["warnings"] = warnings
                result["warning"] = " ".join(warnings)
            return result
    except (ValueError, TypeError, AttributeError, KeyError):
        pass
    return {"text": raw, "needs_review": True}
