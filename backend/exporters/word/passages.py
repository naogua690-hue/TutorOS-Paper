"""Passages for render word."""
from __future__ import annotations

import re
from backend.docx_helpers import _stem_blocks, table, unescape_literal_newlines
from backend.exporters.word.rich import _native
from backend.word_rich import rich_text
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt


from backend.domain.slots import TOKEN as _INLINE_BLANK_TOKEN_RE


def _passage_has_inline_blank(body: str) -> bool:
    return bool(body and _INLINE_BLANK_TOKEN_RE.search(body))


def _strip_leading_passage_label(body: str, label: str) -> str:
    """Strip a redundant standalone first-line label (e.g. 'A', 'Passage A', '(A)') matching the emitted label."""
    if not body or not label:
        return body
    raw_lines = body.splitlines()
    first_idx = next((i for i, ln in enumerate(raw_lines) if ln.strip()), None)
    if first_idx is None:
        return body
    first_line = raw_lines[first_idx].strip()
    pat = re.compile(
        rf"^(?:(?:passage|text|part)\s+)?[（(\[【]?\s*{re.escape(label)}\s*(?:篇)?[)）\]】]?[.．:：、]?$",
        re.IGNORECASE,
    )
    if pat.match(first_line):
        rest = "\n".join(raw_lines[first_idx + 1 :])
        if rest.strip():
            return rest
    return body


_WORD_BANK_LINE_RE = re.compile(
    r"^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$",
    re.I,
)


def _format_word_bank_items(raw_items: str) -> str:
    text = (raw_items or "").strip()
    if re.search(r"[|｜,，、\u3000]", text):
        parts = [p.strip() for p in re.split(r"[|｜,，、\u3000]+", text) if p.strip()]
    else:
        parts = [p.strip() for p in text.split() if p.strip()]
    return "   ".join(parts) if parts else text


def _word_bank_box(doc, line: str, profile: dict) -> None:
    """Render a word bank line inside a clean single-cell bordered box."""
    m = _WORD_BANK_LINE_RE.match(line.strip())
    body_text = _format_word_bank_items(m.group(1)) if m else line.strip()
    grid = doc.add_table(rows=1, cols=1, style="TOSWordBank")
    grid.alignment = WD_TABLE_ALIGNMENT.CENTER
    grid.autofit = False
    section = doc.sections[0]
    width = section.page_width - section.left_margin - section.right_margin
    grid.columns[0].width = width
    tblPr = grid._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right"):
        edge = OxmlElement("w:" + side)
        for key, value in {"val": "single", "sz": "6", "color": "444444"}.items():
            edge.set(qn("w:" + key), value)
        borders.append(edge)
    tblPr.append(borders)
    cell_mar = OxmlElement("w:tblCellMar")
    for side, val in (("top", "70"), ("bottom", "70"), ("left", "140"), ("right", "140")):
        edge = OxmlElement("w:" + side)
        edge.set(qn("w:w"), val)
        edge.set(qn("w:type"), "dxa")
        cell_mar.append(edge)
    tblPr.append(cell_mar)
    row = grid.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    cell = row.cells[0]
    cell.width = width
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = Pt(max(13.0, profile["line_pt"] * 0.9))
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
    p.paragraph_format.keep_together = True
    p.paragraph_format.keep_with_next = True
    label_run = p.add_run("备选词：")
    label_run.bold = True
    rich_text(p, _native(body_text, profile))


def compact_data_passage(text):
    """Bound the setup and data together. Leave long sources and multiline cells in flow."""
    if not text or len(text) > 480 or "|" not in text:
        return False
    blocks = list(_stem_blocks(text))
    if not blocks or isinstance(blocks[-1], str) or any(not isinstance(b, str) for b in blocks[:-1]):
        return False
    header, rows = blocks[-1]
    return (2 <= len(header) <= 6 and 1 <= len(rows) <= 6
            and sum(b.count("\n") + 1 for b in blocks[:-1]) <= 5
            and all(len(cell) <= 22 for cell in header)
            and all(len(cell) <= 10 for row in rows for cell in row))


def _passage(doc, body: str, title: str, kind: str, index: int, first: int, profile: dict, q_count: int = 0, show_label: bool = True, keep_with_questions: bool = False) -> None:
    body = unescape_literal_newlines(body)
    if kind == "reading" and show_label:
        label = chr(65 + index)
        source = re.match(r"^\s*([一二三四五六七八九十])\s*\n\s*材料[一二三四五六七八九十\d]", body)
        if source:
            label = source[1]
        doc.add_paragraph(f"（{label}）" if source else label, "TOSArticle").paragraph_format.keep_with_next = True
        body = _strip_leading_passage_label(body, label)
    if kind in ("cloze", "grammar", "word_bank", "translation") or _passage_has_inline_blank(body):
        blank_pat = _INLINE_BLANK_TOKEN_RE
        matched_nums = [int(m[1] or m[2] or m[3]) for m in blank_pat.finditer(body)]
        already_global = bool(
            matched_nums
            and first > 1
            and min(matched_nums) >= first
            and (q_count <= 0 or max(matched_nums) < first + q_count)
        )
        single_q_multi_blank = bool(
            q_count == 1
            and len(matched_nums) > 1
            and min(matched_nums) == 1
        )

        def replace(m):
            raw_n = int(m[1] or m[2] or m[3])
            n = raw_n if (already_global or single_q_multi_blank) else first + raw_n - 1
            return f"___{n}___" if kind == "cloze" else f"({n}) __________"

        body = blank_pat.sub(replace, body)
    blocks = list(_stem_blocks(body))
    has_table_block = any(not isinstance(b, str) for b in blocks)
    if has_table_block and kind not in ("cloze", "grammar", "word_bank"):
        for b_idx, blk in enumerate(blocks):
            if not isinstance(blk, str):
                columns, data = blk
                linked = keep_with_questions and b_idx == len(blocks) - 1 and compact_data_passage(body)
                grid = table(doc, columns, data, [min(4.2, 17 / max(1, len(columns)))] * len(columns),
                             centered=True, compact=linked)
                if linked:
                    for cell in grid.rows[-1].cells:
                        cell.paragraphs[-1].paragraph_format.keep_with_next = True
                    doc.paragraphs[-1].paragraph_format.keep_with_next = True  # spacer
                continue
            lines_in_blk = [s.strip() for s in blk.splitlines() if s.strip()]
            next_is_table = b_idx + 1 < len(blocks) and not isinstance(blocks[b_idx + 1], str)
            for l_idx, line in enumerate(lines_in_blk):
                if _WORD_BANK_LINE_RE.match(line):
                    _word_bank_box(doc, line, profile)
                    continue
                p = doc.add_paragraph(style="TOSPassage")
                if kind == "reading":
                    p.paragraph_format.first_line_indent = Pt(2 * profile["body_pt"])
                rich_text(p, _native(line, profile))
                wrap = OxmlElement("w:wordWrap")
                wrap.set(qn("w:val"), "1")
                p._p.get_or_add_pPr().append(wrap)
                is_caption = len(line) <= 80 and bool(re.match(r"^(?:图|表)\s*[0-9一二三四五六七八九十]+(?:[\s\u3000:：.、]|$)", line))
                if (keep_with_questions and b_idx == len(blocks) - 1) or is_caption or (next_is_table and l_idx == len(lines_in_blk) - 1):
                    p.paragraph_format.keep_with_next = True
        return
    lines = [s.strip() for s in body.splitlines() if s.strip()]
    _ATTRIBUTION_ENDNOTE_RE = re.compile(
        r"^(?:[（(]\s*(?:有删改|节选|选自|摘自|改编|作者|原文)[^）)]*[）)]|——\s*(?:选自|摘自|节选))"
    )
    count = 0
    for pos, line in enumerate(lines):
        if _WORD_BANK_LINE_RE.match(line):
            _word_bank_box(doc, line, profile)
            continue
        role = "Passage"
        is_endnote = False
        if profile.get("numbered_paragraphs"):
            if "现代文" in title:
                if _ATTRIBUTION_ENDNOTE_RE.match(line):
                    role = "Passage"
                    is_endnote = True
                elif pos == 0 and len(lines) > 1 and len(line) < 24 and not re.search(r"[，。？！①]", line):
                    role = "Article"
                else:
                    role = "Prose"
                    count += 1
                    if not re.match(r"[①-⑳]|^（\d+）", line):
                        line = (chr(0x245F + count) if count <= 20 else f"（{count}）") + line
            elif "古诗" in title and len(line) < 45:
                role = "Poem"
        p = doc.add_paragraph(style="TOS" + role)
        if is_endnote:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        elif role == "Passage" and kind in ("reading", "cloze", "grammar"):
            p.paragraph_format.first_line_indent = Pt(2 * profile["body_pt"])
        rich_text(p, _native(line, profile))
        wrap = OxmlElement("w:wordWrap")
        wrap.set(qn("w:val"), "1")
        p._p.get_or_add_pPr().append(wrap)
        is_caption = len(line) <= 80 and bool(re.match(r"^(?:图|表)\s*[0-9一二三四五六七八九十]+(?:[\s\u3000:：.、]|$)", line))
        if role == "Article" or is_caption or (role == "Poem" and pos < len(lines) - 1):
            p.paragraph_format.keep_with_next = True
        elif keep_with_questions or (kind == "reading" and pos == len(lines) - 1 and len(body) <= 1200):
            p.paragraph_format.keep_with_next = True
