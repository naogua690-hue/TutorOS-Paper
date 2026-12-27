"""Student for render word."""
from __future__ import annotations

import re
from backend.docx_helpers import _question_parts, _stem_blocks, paper_text, table
from backend.exporters.word.choices import _choice_columns, _choice_grid
from backend.exporters.word.images import _picture
from backend.exporters.word.rich import _keep_ranges_together, _native
from backend.exporters.word.space import _essay_grid, _space
from backend.math_omml import append_equation, stack_legacy_fractions
from backend.print_rules import (
    answer_area,
    essay_cell_mm,
    is_binary_tf_options,
    is_true_false_question,
    needs_working_prefix,
    normalize_true_false_stem,
    part_lines,
)
from backend.word_rich import rich_text
from docx.shared import Mm, Pt
from docx.oxml import OxmlElement
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT


_LETTER_SALUTATION_RE = re.compile(
    r"^\s*Dear\s+[^.!?\n]{1,60}[,，:]\s*$",
    re.IGNORECASE,
)


def _student(doc, image_resolver, no, q, score, kind, profile, *, direction="", subsequent=False, keep_next_question=False, forced_columns: int | None = None):
    payload = q.get("payload") or {}
    stem, parts = _question_parts(paper_text(q["stem"]), payload.get("subparts", []))
    raw_options = q.get("options")
    is_tf = is_true_false_question(q, kind)
    options = [] if (is_tf and is_binary_tf_options(raw_options or [])) else raw_options
    if len(parts) == 1 and (options or kind == "fill"):
        if parts[0]["text"].strip() not in stem:
            stem += parts[0]["text"]
        parts = []
    if len(parts) == 1 and parts[0]["text"].strip() in stem:
        parts = []
    eff_kind = "true_false" if is_tf else kind
    area, lines = answer_area(q, eff_kind, profile)
    closing = None
    if eff_kind == "writing" and area == "lines":
        closing = re.search(r"(?im)^\s*((?:Yours(?: sincerely| truly| faithfully)?|Best wishes|Regards|Sincerely)[,，]\s*\n[^\n]+)\s*$", stem)
        if closing:
            stem = re.sub(r"(?m)^\s*[_＿]{3,}\s*$", "", stem[:closing.start()]).rstrip()
    short = area in ("lines", "working") and eff_kind != "writing"
    if profile.get("materials"):
        stem = re.sub(r"(?<!^)(?<!\n)(?=材料[一二三四五六七八九十\d]+[：:])", "\n", stem)
    if is_tf:
        stem = normalize_true_false_stem(stem)
    elif kind == "choice" and not re.search(r"[（(][\s　]*[）)]|_{2,}|[?？:：]$", stem):
        stem += "（　　）"
    if not is_tf and kind == "fill" and not parts and not re.search(r"[_＿]{2,}|[（(]\s*[）)]|\\underline|○|〇", stem):
        stem += "　________"
    if score is not None and not parts:
        score_str = f"{score:g}"
        stem = re.sub(rf"\s*[（(]\s*{re.escape(score_str)}\s*分\s*[）)]\s*$", "", stem).rstrip()
    head = f"{no}.\u00a0" if score is None else f"{no}.（{score:g} 分）"
    blank_widths = payload.get("blank_widths") if not options else None
    blank_cursor = [0]
    chain = []
    for block in _stem_blocks(stem):
        if not isinstance(block, str):
            if head:
                chain.append(doc.add_paragraph(head, "TOSStem"))
                head = ""
            columns, data = block
            table(doc, columns, data, [min(4.2, 17 / len(columns))] * len(columns), centered=True)
            continue
        for line in block.splitlines():
            if not line.strip():
                continue
            material = profile.get("materials") and re.match(r"材料[一二三四五六七八九十\d]+", line)
            p = doc.add_paragraph(style="TOSMaterial" if material else "TOSStem")
            if head:
                p.add_run(head).bold = True
                head = ""
            rich_text(
                p,
                _native(_keep_ranges_together(line.strip()), profile),
                blank_width=8 if options else 9,
                blank_widths=blank_widths,
                blank_cursor=blank_cursor,
            )
            chain.append(p)
    if head:
        chain.append(doc.add_paragraph(head, "TOSStem"))
    content = payload.get("content") or []
    # Short arithmetic: give pupils a working column alongside the diagram.
    # Keep full-width space for proofs, multipart questions and explicit layouts.
    if (q.get("subject_id") == "math" and not options and not parts and area == "lines"
            and 2 <= lines <= 5 and len(stem) <= 125 and len(content) == 1 and content[0]["type"] == "image"
            and not q.get("answer_area") and not payload.get("answer_area") and not q.get("passage_id")
            and re.search("线段图|条形图|条形统计图|柱状图", stem)
            and not re.search("画出|补全|作图|证明|推导|函数", stem)):
        for p in chain:
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.keep_together = True
        row_table = doc.add_table(rows=1, cols=2, style="TOSFigureWork")
        row_table.autofit = False
        row = row_table.rows[0]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        left, right = row.cells
        width = 210 - 2 * profile["margin_x_mm"]
        for col, cell, size in zip(row_table.columns, row.cells, (80, width-80)):
            col.width = cell.width = Mm(size)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        pic = left.paragraphs[0]
        pic.paragraph_format.space_after = Pt(0)
        _picture(pic, image_resolver, content[0], width_mm=76)
        _space(right, max(4, lines), reuse_first=True)
        return
    for block in content:
        p = doc.add_paragraph(style="TOSStem")
        if block["type"] == "text":
            rich_text(p, _native(paper_text(block["text"]), profile))
        elif block["type"] == "math":
            append_equation(p, stack_legacy_fractions(block["source"]))
        elif block["type"] == "image":
            _picture(p, image_resolver, block, compact=bool(profile.get("compact")), ultra_compact=bool(profile.get("ultra_compact")))
        chain.append(p)
    if subsequent and area == "essay_grid" and chain:
        chain[0].paragraph_format.page_break_before = True
    columns = (
        forced_columns
        if (options and forced_columns in (1, 2, 4) and len(options) == 4 and not any("\n" in o for o in options))
        else (_choice_columns(options) if options else 1)
    )
    if options and columns == 1:
        for i, opt in enumerate(options):
            p = doc.add_paragraph(style="TOSOption")
            p.add_run(chr(65 + i) + ".\u00a0")
            rich_text(p, _native(paper_text(opt), profile))
            chain.append(p)
    compact = short and lines <= 8 and len(stem) + sum(len(part["text"]) for part in parts) <= 360 and len(parts) <= 3
    has_media_img = any(b.get("type") == "image" for b in payload.get("content", []))
    has_subpart_stem = bool(parts) or len(chain) >= 2
    salutation_idx = (
        next((i for i, p in enumerate(chain) if _LETTER_SALUTATION_RE.match(p.text)), None)
        if eff_kind == "writing"
        else None
    )
    keep_letter_opening = (
        salutation_idx is not None
        and sum(len(cp.text) for cp in chain[salutation_idx:]) <= 400
    )
    for i, p in enumerate(chain):
        p.paragraph_format.keep_together = len(p.text) <= 360
        is_tail_anchor = i == len(chain) - 1 and (parts or short or eff_kind == "writing" or keep_next_question)
        is_salutation_anchor = salutation_idx is not None and (
            i == salutation_idx or (keep_letter_opening and i > salutation_idx)
        )
        p.paragraph_format.keep_with_next = bool(
            is_tail_anchor
            or is_salutation_anchor
            or (
                len(stem) <= 500
                and (
                    columns > 1
                    or (options and i < len(chain) - 1)
                    or (has_media_img and i < len(chain) - 1)
                    or (has_subpart_stem and short and i < len(chain) - 1)
                    or compact
                    or (parts and profile.get("materials") and len(stem) <= 360)
                )
            )
        )
    if columns > 1:
        _choice_grid(doc, options, columns, profile)
        if keep_next_question and doc.tables:
            for cell in doc.tables[-1].rows[-1].cells:
                cell.paragraphs[0].paragraph_format.keep_with_next = True

    allocations = part_lines(parts, lines) if short else []
    keep_whole_parts = bool(short and len(parts) >= 2 and lines <= 20 and len(stem) + sum(len(part["text"]) for part in parts) <= 520)
    for i, part in enumerate(parts, 1):
        p = doc.add_paragraph(style="TOSPart")
        if len(parts) > 1:
            p.add_run(f"（{i}）").bold = True
        body = re.sub(r"^\s*[(（]\d+[)）]\s*", "", paper_text(part["text"]))
        if part.get("points"):
            body = re.sub(rf"[（(]\s*{re.escape(str(part['points']))}\s*分\s*[）)]\s*$", "", body)
        rich_text(p, _native(body, profile))
        if part.get("points") and len(parts) > 1:
            p.add_run(f"（{part['points']:g}\u00a0分）").bold = True
        part_rows = allocations[i - 1] if short else 0
        p.paragraph_format.keep_together = len(body) <= 360
        p.paragraph_format.keep_with_next = bool(part_rows > 0 or ((compact or keep_whole_parts) and i < len(parts)))
        if short and part_rows > 0:
            part_working = (area == "working") and needs_working_prefix(
                q, eff_kind, profile, part_text=part.get("text") or ""
            )
            effective_rows = max(4, part_rows) if (part_working and not profile.get("compact")) else part_rows
            _space(doc, effective_rows, working=part_working, follow=(compact or keep_whole_parts) and i < len(parts))
    if area == "essay_grid":
        if chain:
            chain[-1].paragraph_format.space_after = Pt(max(8, profile.get("gap_pt", 4)))
        from backend.print_rules import essay_grid_spec
        grid_rows, grid_cols = essay_grid_spec(q, stem, profile, fallback_rows=lines)
        height = essay_cell_mm(stem, direction, profile, grid_rows)
        _essay_grid(doc, grid_rows, height, start_cells=0, cols=grid_cols)
    elif area in ("working", "lines") and (not parts or not short):
        _space(doc, lines, working=area == "working")
        if closing:
            doc.paragraphs[-1].paragraph_format.keep_with_next = True
            doc.add_paragraph(closing.group(1))
