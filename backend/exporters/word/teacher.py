"""Teacher for render word."""
from __future__ import annotations

import re
from backend.docx_helpers import unescape_literal_newlines
from backend.exporters.word.common import ImageResolver
from backend.exporters.word.images import _picture
from backend.exporters.word.rich import _native
from backend.word_rich import rich_text
from backend.quality.scoring import _BAND
from decimal import Decimal


def _teacher_text(value: str) -> str:
    text = unescape_literal_newlines(str(value or ""))
    text = re.sub(r'(?i)\A\s*["\']?(?:answers?|explanation)["\']?\s*[:：]\s*', "", text).strip()
    # P2-07: strip leaked internal field name `rubric` from teacher printouts.
    text = re.sub(r"评分(?:要点|标准)?\s*见\s*rubric[。．.]?", "评分标准见下。", text, flags=re.I)
    text = re.sub(r"[（(]\s*rubric\s*[)）]", "", text, flags=re.I)
    text = re.sub(r"\brubric\b", "评分标准", text, flags=re.I)
    return text.strip()


def _is_english_writing(text: str) -> bool:
    if not text:
        return False
    latin = len(re.findall(r"[A-Za-z]", text))
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    return latin >= 30 and latin > cjk * 2


def _split_teacher_essay_lines(text: str) -> list[str]:
    """Convert Chinese semicolons erroneously used as paragraph breaks in English or Chinese model essays."""
    if _is_english_writing(text):
        normalized = re.sub(r"\s*；\s*", "\n", text)
    else:
        # P2-01: split Chinese essay "标题；正文..." onto separate lines when prefix looks like a short title.
        normalized = re.sub(r"^([^\n；。！？]{1,22})；\s*(?=[\u4e00-\u9fff“「（(])", r"\1\n", str(text or "").strip())
    return [line.strip() for line in normalized.splitlines() if line.strip()]


def _split_math_steps(text: str) -> list[str]:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if len(lines) > 1:
        return lines
    if re.search(r"（[1-9]\d*）|\([1-9]\d*\)|①|②|解[:：]", text):
        parts = [p.strip() for p in re.split(r"(?<!第)(?=(?:第?（[1-9]\d*）|[①②③④⑤]))", text) if p.strip()]
        if len(parts) > 1:
            return parts
    return lines


def _grouped_criteria(steps, part_count):
    """Join semicolon-split continuations only under complete, ordered part labels."""
    groups = []
    for step in steps:
        text = _teacher_text(step["criterion"])
        match = re.match(r"^第\s*[（(](\d+)[）)]\s*问\s*\d+(?:\.\d+)?\s*分\s*[：:]", text)
        if match:
            if int(match[1]) != len(groups) + 1:
                return []
            groups.append((match[0], [text[match.end():]]))
        elif groups:
            groups[-1][1].append(text)
        else:
            return []
    return groups if len(groups) == part_count else []


def _aligned_rubric(parts, answers, methods):
    if len(parts) < 2 or len(parts) != len(answers) or len(methods) != 1:
        return []
    groups = _grouped_criteria(methods[0].get("steps") or [], len(parts))
    for index, ((label, _), part, answer) in enumerate(zip(groups, parts, answers), 1):
        mark = re.search(r"问\s*(\d+(?:\.\d+)?)", label)
        number = re.match(r"^\s*[（(](\d+)[）)]", answer)
        if (not mark or part.get("points") is None or Decimal(mark[1]) != Decimal(str(part["points"]))
                or (number and int(number[1]) != index)):
            return []
    return groups


def _rating_bands(steps):
    """Keep descriptors with their band instead of listing each as an extra mark."""
    bands = []
    for step in steps:
        text = _teacher_text(step["criterion"])
        match = _BAND.match(text)
        if match:
            bands.append((match[0], [text[match.end():].lstrip("：: ")]))
        elif bands and not re.search(r"\d\s*分", text):
            bands[-1][1].append(text)
        else:
            return []
    return bands if len(bands) >= 2 else []


def _teacher(doc, no, q, score, profile, quick, image_resolver: ImageResolver | None = None):
    answers = [_teacher_text(a) for a in q.get("answers") or []]
    payload = q.get("payload") or {}
    parts = payload.get("subparts") or []
    rubric_meta = payload.get("rubric") or {}
    methods = rubric_meta.get("methods", [])
    aligned = [] if quick else _aligned_rubric(parts, answers, methods)
    is_writing = q.get("qtype") == "writing"
    # Multiline imports may represent the heading, title and body as
    # separate answer entries. They are one model essay, not alternatives.
    if is_writing and len(answers) > 1 and re.fullmatch(r"(?:参考)?范文[：:]?", answers[0]):
        answers = ["\n".join(answers[1:])]
    subpart_mismatch = len(parts) > 0 and len(answers) != len(parts)
    multi = len(answers) > 1 and (len(parts) == len(answers) or q["qtype"] == "solution")
    p = doc.add_paragraph(style="TOSAnswer")
    p.add_run(f"{no}.（{score:g} 分）").bold = True
    p.paragraph_format.keep_together = sum(map(len, answers)) <= 360
    if multi:
        if subpart_mismatch:
            p.add_run(f"参考答案（共 {len(parts)} 小问，答案按序 {len(answers)} 项，请核对对应关系）").bold = True
        else:
            p.add_run("参考答案").bold = True
        p.paragraph_format.keep_with_next = True
        for j, answer in enumerate(answers, 1):
            sub = doc.add_paragraph(style="TOSCriterion")
            if not re.match(r"^\s*[（(]\d+[)）]", answer):
                sub.add_run("• " if subpart_mismatch else f"（{j}）").bold = True
            rich_text(sub, _native(answer, profile))
            sub.paragraph_format.keep_together = True
            if aligned:
                label, criteria = aligned[j - 1]
                sub.paragraph_format.keep_with_next = True
                marking = doc.add_paragraph(style="TOSCriterion")
                marking.add_run(label).bold = True
                rich_text(marking, _native("；".join(criteria), profile))
                marking.paragraph_format.keep_together = True
    elif is_writing and len(answers) == 1 and (_is_english_writing(answers[0]) or "\n" in answers[0]):
        essay_lines = _split_teacher_essay_lines(answers[0])
        if len(essay_lines) > 1:
            p.add_run("参考范文").bold = True
            p.paragraph_format.keep_with_next = True
            for index, eline in enumerate(essay_lines):
                title = not index and len(eline) <= 22 and eline in q.get("stem", "")
                ep = doc.add_paragraph(style="TOSArticle" if title else "TOSCriterion")
                ep.paragraph_format.keep_with_next = bool(title)
                rich_text(ep, _native(eline, profile))
        else:
            rich_text(p, _native(essay_lines[0] if essay_lines else "", profile), bold=False)
    else:
        content = "；".join(answers)
        if q.get("options") and len(answers) == 1 and answers[0] in tuple("ABCDEFGH"):
            idx = ord(answers[0]) - 65
            if 0 <= idx < len(q["options"]):
                content += "　" + q["options"][idx]
        if is_writing and _is_english_writing(content):
            essay_lines = _split_teacher_essay_lines(content)
            if len(essay_lines) > 1:
                p.add_run("参考范文").bold = True
                p.paragraph_format.keep_with_next = True
                for eline in essay_lines:
                    ep = doc.add_paragraph(style="TOSCriterion")
                    rich_text(ep, _native(eline, profile))
            else:
                rich_text(p, _native(content, profile), bold=False)
        else:
            rich_text(p, _native(content, profile), bold=(not is_writing))
    if not quick and image_resolver is not None:
        for block in payload.get("content", []):
            if block.get("type") == "image":
                fig_p = doc.add_paragraph(style="TOSStem")
                _picture(fig_p, image_resolver, block, compact=True)
    explanation = re.sub(r"(?:【|\[)?题库\s*#\s*\d+(?:】|\])?", "", q.get("explanation") or "").strip()
    explanation = _teacher_text(explanation)
    if q.get("options") and len(answers) == 1 and re.fullmatch("[A-H]", answers[0]):
        explanation = re.sub(rf"^(?:参考)?答案\s*[:：]?\s*{answers[0]}\s*[。．.]\s*", "", explanation)
    answer_text = "；".join(answers)
    if explanation and answer_text and (is_writing or len(answer_text) >= 80):
        if "【参考范文】" in explanation and answer_text[:60] in explanation:
            explanation = re.sub(r"\n*【参考范文】[\s\S]*$", "", explanation).strip()
    if not quick and explanation and explanation not in answers:
        if not multi and len("".join(answers)) < 280:
            p.paragraph_format.keep_with_next = True
        if is_writing and _is_english_writing(explanation):
            for line in _split_teacher_essay_lines(explanation):
                a = doc.add_paragraph(style="TOSAnalysis")
                rich_text(a, _native(line, profile))
        elif q.get("qtype") in ("solution", "calculation") and score >= 4:
            for line in _split_math_steps(explanation):
                a = doc.add_paragraph(style="TOSAnalysis")
                rich_text(a, _native(line, profile))
        else:
            a = doc.add_paragraph(style="TOSAnalysis")
            if not q.get("options") and methods and not re.match(r"^(?:解[析答]|评[分析]|思路|说明)", explanation):
                a.add_run("解析　").bold = True
            rich_text(a, _native(explanation, profile))
    if quick or q.get("options") or aligned:
        return
    hide_auto_points = bool(rubric_meta.get("hide_auto_points"))
    for i, method in enumerate(methods, 1):
        if len(methods) > 1:
            label = doc.add_paragraph(method.get("name") or f"解法 {i}", "TOSCriterion")
            label.paragraph_format.keep_with_next = True
        steps = method.get("steps") or []
        if hide_auto_points and (bands := _rating_bands(steps)):
            for label, items in bands:
                band = doc.add_paragraph(style="TOSCriterion")
                band.add_run(label + "　").bold = True
                rich_text(band, _native("；".join(filter(None, items)), profile))
                band.paragraph_format.keep_together = True
            continue
        if len(parts) >= 2:
            groups = _grouped_criteria(steps, len(parts))
            if groups:
                for label, items in groups:
                    sub = doc.add_paragraph(style="TOSCriterion")
                    sub.add_run(label).bold = True
                    rich_text(sub, _native("；".join(items), profile))
                    sub.paragraph_format.keep_together = True
                continue
        from backend.text_parser import strip_rubric_prefix
        from backend.to_material import extract_explicit_line_score
        for j, step in enumerate(steps):
            sub = doc.add_paragraph(style="TOSCriterion")
            criterion_raw = strip_rubric_prefix(_teacher_text(step["criterion"]))
            explicit = extract_explicit_line_score(criterion_raw)
            # Numbered criteria with their own marks already have a label and a score.
            # Preserve the complete original criterion instead of printing three numbers.
            numbered = explicit is not None and re.match(r"^\d+[.．、]\s*\D", criterion_raw)
            if not numbered:
                if not hide_auto_points and (explicit is None or explicit == Decimal(str(step["points"]))):
                    suffix = re.search(r"[，,]?\s*(?<![获赢未不少])可?得\s*(\d+(?:\.\d+)?)\s*分(?=[。.]?$|[，,]\s*共\s*\d+(?:\.\d+)?\s*分[。.]?$)", criterion_raw)
                    if not suffix:
                        suffix = re.search(r"[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[）)][。.]?$", criterion_raw)
                    if suffix and suffix.start() and Decimal(suffix[1]) == Decimal(str(step["points"])):
                        criterion_raw = criterion_raw[:suffix.start()] + criterion_raw[suffix.end():].rstrip("。.")
                        sub.add_run(f"{step['points']:g} 分　").bold = True
                    elif explicit is None:
                        sub.add_run(f"{step['points']:g} 分　").bold = True
                else:
                    sub.add_run("•　").bold = True
            rich_text(sub, _native(criterion_raw, profile))
            sub.paragraph_format.keep_together = True
            sub.paragraph_format.keep_with_next = j < len(steps) - 1 and len(steps) <= 5
