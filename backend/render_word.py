"""Clean Word (.docx) renderer extracted from TutorOS print_document, decoupled from SQLite."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from io import BytesIO
from itertools import groupby
import json
import re
from typing import Callable

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from PIL import Image, ImageOps

from backend.diagrams import passage_payload, verify_image_bytes
from backend.docx_helpers import (
    _question_parts,
    _scale_math,
    _stem_blocks,
    groups,
    normalize_degree_notation,
    normalize_option,
    paper_text,
    setup_document,
    table,
    unescape_literal_newlines,
)
from backend.math_omml import append_equation, stack_legacy_fractions
from backend.print_rules import (
    ESSAY_CELL_MM,
    ESSAY_COLUMNS,
    answer_area,
    essay_cell_mm,
    is_binary_tf_options,
    is_true_false_question,
    needs_working_prefix,
    normalize_true_false_stem,
    part_lines,
    print_profile,
    section_break,
)
from backend.word_rich import rich_text


ImageResolver = Callable[[dict], bytes]


def filename(subject: str, title: str, audience: str, extension: str) -> str:
    def clean(s):
        return re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "", str(s or "")).strip(" .")[:72]

    label = {
        "student": "学生卷",
        "teacher": "教师版",
        "teacher_quick": "简答版",
        "error_notebook": "错题本",
    }.get(audience, "教师版")
    return f"{clean(subject) or '综合'}_{clean(title) or '练习'}_{label}.{extension}"


_BARE_LATEX_CMD_RE = re.compile(
    r"\\(?:sin|cos|tan|cot|theta|alpha|beta|gamma|mu|pi|frac|dfrac|tfrac|sqrt|cdot|times|pm|le|leq|ge|geq|ne|neq|mathrm|text)\b"
)
_BARE_LATEX_SPAN_RE = re.compile(
    r"(?:[A-Za-z0-9_{}^()+\-*/=]*\\[A-Za-z]+(?:\{(?:[^{}]|\{[^{}]*\})*\})*)+"
    r"(?:[A-Za-z0-9_{}^()+\-*/=]|\\[A-Za-z]+(?:\{(?:[^{}]|\{[^{}]*\})*\})*)*"
)


_RANGE_WRAP_RE = re.compile(r"(\d+)\s*([—–~～-])\s*(\d+)(\s*[字分词题秒项条个]?)")


def _keep_ranges_together(text: str) -> str:
    """Prevent line breaks inside numeric ranges like '100—200 字' in student stems."""
    if not text:
        return text
    return _RANGE_WRAP_RE.sub(
        lambda m: f"{m.group(1)}\u2060{m.group(2)}\u2060{m.group(3)}"
        + (f"\u00a0{m.group(4).strip()}" if m.group(4).strip() else m.group(4)),
        text,
    )


def _wrap_bare_latex(text: str) -> str:
    """Wrap undelimited LaTeX math fragments (e.g. mg\\cos\\theta) in $...$ without touching already-delimited spans."""
    if not text or "\\" not in text:
        return text
    parts = re.split(r"((?<!\\)\$\$[^\n$]+\$\$|(?<![\\$])\$[^\n$]+?(?<!\\)\$)", text)
    for i in range(0, len(parts), 2):
        seg = parts[i]
        if "\\" not in seg:
            continue
        def _wrap(m: re.Match) -> str:
            tok = m.group(0)
            if not _BARE_LATEX_CMD_RE.search(tok):
                return tok
            return "$" + tok + "$"
        parts[i] = _BARE_LATEX_SPAN_RE.sub(_wrap, seg)
    return "".join(parts)


def _native(text: str, style: dict) -> str:
    """Format unambiguous unmarked formulae as well as delimited math."""
    text = normalize_degree_notation(text)
    text = _wrap_bare_latex(text)
    arg = r"\{(?:[^{}\n$]|\{[^{}\n$]*\})+\}"
    text = re.sub(
        r"(?<!\\)\${1,2}[^$\n]+\${1,2}|(?<!\\)\\(?:frac" + arg + arg + r"|mathrm" + arg + r")",
        lambda m: m[0] if m[0].startswith("$") else "$" + m[0] + "$",
        text,
    )
    if not style.get("equations"):
        return text

    def math(source: str) -> str:
        source = re.sub(r"\\mathrm\{\s*\^\{?\\circ\}?\s*C\}", "℃", source)
        source = re.sub(r"\\?\^\s*(?:\{\s*\\circ\s*\}|\\circ\b)", "°", source)
        if source.strip() in ("°", "℃"):
            return source.strip()
        source = re.sub(r"_{3,}", lambda m: r"\text{＿＿＿＿}", source)
        if style.get("chemistry"):
            source = re.sub(
                r"\\mathrm\{((?:[A-Z][a-z]?\d*)+)\}",
                lambda m: r"\ce{" + m[1] + "}" if re.search(r"\d", m[1]) else m[0],
                source,
            )
            source = re.sub(
                r"(?<![\\A-Za-z{])((?:[A-Z][a-z]?\d*){2,})(?![A-Za-z}])",
                lambda m: r"\ce{" + m[0] + "}" if re.search(r"\d", m[0]) else m[0],
                source,
            )
            source = re.sub(
                r"(?<=\d)\s*(m/s|km/h|kg|cm|mm|kW|kJ|mL|[gmsVAWJN])\b",
                lambda m: r"\,\mathrm{" + m[1] + "}",
                source,
            )
        source = re.sub(r"\\(?:left|right)(?=[()\[\]])", "", source)
        source = re.sub(r"(?<!\\)\b(sin|cos|tan|log|ln)(?=\s|[({])", r"\\\1", source)
        return "$" + stack_legacy_fractions(source) + "$"

    def convert(m):
        raw = m[0]
        if raw.startswith("$"):
            return math(raw.strip("$"))
        if re.fullmatch(r"[A-Za-z]_(?:\{[A-Za-z0-9']{1,3}\}|\d{1,2}|[A-Z][0-9]?)", raw):
            base, sub = raw.split("_", 1)
            sub_body = sub if sub.startswith("{") else "{" + sub + "}"
            return "$" + base + "_" + sub_body + "$"
        return normalize_option(raw, chemistry=style.get("chemistry", False))

    return re.sub(
        r"(?<!\\)\${1,2}[^$\n]+\${1,2}"
        r"|(?<![a-zA-Z0-9_\\.·⋅/^])[a-zA-Z0-9]+/[1-9][0-9]*(?![a-zA-Z0-9_.·⋅/^Ω℃°])"
        r"|(?<![a-zA-Z0-9_\\])(?:[A-Za-z]_(?:\{[A-Za-z0-9']{1,3}\}|\d{1,2}|[A-Z][0-9]?)|"
        r"[A-Za-z0-9]+\^-?\d+|(?:√|sqrt)\d+|(?:[A-Z][a-z]?[₀-₉\d]*){1,5}[₀-₉\d]+)(?![a-zA-Z0-9_])",
        convert,
        text,
    )


def _styles(doc, profile: dict) -> None:
    normal = doc.styles["Normal"]
    normal.font.size = Pt(profile["body_pt"])
    fmt = normal.paragraph_format
    fmt.line_spacing = Pt(profile["line_pt"])
    fmt.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
    fmt.space_before, fmt.space_after = Pt(0), Pt(profile["gap_pt"])
    fmt.widow_control = True
    for role in (
        "Header", "Identity", "Section", "Direction", "Passage", "Article", "Prose", "Poem", "Material",
        "Stem", "Option", "Part", "Answer", "Analysis", "Criterion", "Line", "Space", "Working",
    ):
        style = doc.styles.add_style("TOS" + role, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = normal
        fmt = style.paragraph_format
        if role in {"Header", "Identity", "Section", "Article", "Direction"}:
            fmt.keep_with_next = True
            if role not in {"Direction", "Identity"}:
                style.font.bold = False
                size = {"Header": "title_pt", "Section": "section_pt", "Article": "article_pt"}[role]
                style.font.size = Pt(profile[size])
                style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "黑体")
                is_c = bool(profile.get("compact"))
                fmt.space_before = Pt((3 if is_c else 8) if role == "Section" else (1 if is_c else 2) if role == "Article" else 0)
                fmt.space_after = Pt((2 if is_c else 4) if role == "Header" else (1 if is_c else 3) if role == "Section" else 1)
        if role in {"Header", "Identity", "Article", "Poem"}:
            fmt.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if role == "Identity":
            style.font.size = Pt(10)
            fmt.space_before = Pt(2)
            fmt.space_after = Pt(8)
        if role in {"Direction", "Analysis", "Criterion"}:
            style.font.size = Pt(profile["direction_pt"])
            if role == "Direction":
                fmt.space_after = Pt(2)
        if role in {"Prose", "Passage"}:
            fmt.first_line_indent = Pt(profile["indent"] * profile["body_pt"])
        if role in {"Stem", "Answer"}:
            fmt.space_before = Pt(7 if role == "Answer" else profile.get("stem_space_pt", 4))
        if role in {"Material", "Criterion", "Option", "Part", "Analysis"}:
            fmt.left_indent = Mm(6)
        if role in {"Analysis", "Criterion"}:
            fmt.space_after = Pt(profile.get("analysis_after_pt", 2))
            fmt.line_spacing = Pt(profile.get("analysis_line_pt", 18))
            fmt.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
        if role == "Option":
            fmt.space_after = Pt(0)
            fmt.line_spacing = Pt(12.0 if profile.get("compact") else 17)
            fmt.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
        if role in {"Line", "Space", "Working"}:
            fmt.space_after = Pt(0)
            fmt.line_spacing = Mm(profile["answer_mm"])
            fmt.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    for name in ("TOSCloze", "TOSChoices", "TOSEssay", "TOSWordBank"):
        doc.styles.add_style(name, WD_STYLE_TYPE.TABLE)


def _choice_columns(options: list[str]) -> int:
    if len(options) != 4 or any("\n" in o for o in options):
        return 1

    def span(o: str) -> int:
        plain = re.sub(r"\\(?:frac|mathrm|text)|[$}{]", "", o)
        return sum(1 if c.isascii() else 2 for c in plain)

    limit = max(map(span, options))
    return 4 if limit <= 13 else 2 if limit <= 32 else 1


def _group_choice_columns(questions: list[dict]) -> int | None:
    cols = [_choice_columns(q["options"]) for q in questions if q.get("options")]
    return min(cols) if cols else None


def _norm_dup(text: str) -> str:
    return re.sub(r"[\s。，,；;：:、.．!?？！]+", "", str(text or "")).lower()


def _is_redundant_direction(direction: str, title: str, questions: list[dict]) -> bool:
    nd = _norm_dup(direction)
    if not nd:
        return True
    nt = _norm_dup(re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", str(title or "")))
    if nt and nd == nt:
        return True
    if len(questions) == 1:
        ns = _norm_dup(questions[0].get("stem") or "")
        if ns and (nd == ns or (min(len(nd), len(ns)) >= 12 and (ns in nd or nd in ns))):
            return True
    return False


def _choice_grid(doc, options: list[str], columns: int, profile: dict) -> None:
    grid = doc.add_table(rows=4 // columns, cols=columns, style="TOSChoices")
    grid.autofit = False
    section = doc.sections[0]
    width = (section.page_width - section.left_margin - section.right_margin) // columns
    for col in grid.columns:
        col.width = width
    for j, row in enumerate(grid.rows):
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for k, cell in enumerate(row.cells):
            i = j * columns + k
            cell.width = width
            line = cell.paragraphs[0]
            line.paragraph_format.keep_together = True
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            line.paragraph_format.line_spacing = Pt(18)
            line.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
            line.paragraph_format.keep_with_next = j + 1 < len(grid.rows)
            line.paragraph_format.space_after = Pt(1)
            line.add_run("ABCD"[i] + ".\u00a0")
            rich_text(line, _native(paper_text(options[i]), profile))


def _cloze_grid(doc, rows: list[dict], start: int, profile: dict) -> None:
    columns = profile["columns"]
    grid = doc.add_table(rows=len(rows), cols=columns, style="TOSCloze")
    grid.autofit = False
    section = doc.sections[0]
    width = (section.page_width - section.left_margin - section.right_margin) // columns
    for col in grid.columns:
        col.width = width
    for no, (row, q) in enumerate(zip(grid.rows, rows), start):
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for n, (cell, option) in enumerate(zip(row.cells, q["options"])):
            cell.width = width
            line = cell.paragraphs[0]
            line.paragraph_format.space_after = Pt(1)
            line.paragraph_format.keep_together = True
            line.paragraph_format.keep_with_next = len(rows) <= 16 and no + 1 < start + len(rows)
            prefix = (str(no).rjust(2, "\u2007") + ".  ") if not n else ""
            rich_text(line, prefix + "ABCD"[n] + ". " + option)


def _set_cell_borders(cell, *, top=None, bottom=None, left="none", right="none") -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for side, spec in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        edge = OxmlElement("w:" + side)
        if spec == "none" or spec is None:
            edge.set(qn("w:val"), "none")
        else:
            sz, color = spec
            edge.set(qn("w:val"), "single")
            edge.set(qn("w:sz"), str(sz))
            edge.set(qn("w:color"), color)
        borders.append(edge)
    tcPr.append(borders)


def _essay_grid(doc, rows: int, cell_mm: float, *, start_cells: int = 0) -> None:
    grid = doc.add_table(rows=0, cols=ESSAY_COLUMNS, style="TOSEssay")
    grid.alignment = WD_TABLE_ALIGNMENT.CENTER
    grid.autofit = False
    tblPr = grid._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        edge = OxmlElement("w:" + side)
        for key, value in {"val": "single", "sz": "4", "color": "999999"}.items():
            edge.set(qn("w:" + key), value)
        borders.append(edge)
    tblPr.append(borders)
    for col in grid.columns:
        col.width = Mm(cell_mm)
    for r_idx in range(1, rows + 1):
        row = grid.add_row()
        row.height = Mm(cell_mm)
        row.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for cell in row.cells:
            cell.width = Mm(cell_mm)
        total_cells = start_cells + r_idx * ESSAY_COLUMNS
        show_mark = total_cells % 200 == 0 or (start_cells == 0 and rows <= 16 and total_cells == 100)
        if show_mark:
            m_row = grid.add_row()
            m_row.height = Mm(3.6)
            m_row.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
            m_row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            merged = m_row.cells[0]
            for extra in m_row.cells[1:]:
                merged = merged.merge(extra)
            merged.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            _set_cell_borders(
                merged,
                top=(4, "999999"),
                bottom=(4, "999999") if r_idx < rows else "none",
                left="none",
                right="none",
            )
            p = merged.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = Pt(9)
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            run = p.add_run(f"{total_cells}字")
            run.font.size = Pt(7.5)
            from docx.shared import RGBColor
            run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)


def _space(doc, count: int, *, working: bool = False, follow: bool = False) -> None:
    for index in range(count):
        p = doc.add_paragraph(
            style="TOSWorking" if working and not index else "TOSSpace" if working else "TOSLine"
        )
        if working and not index:
            p.add_run("解：")
        else:
            p.add_run("\u00a0")
        if not working:
            border = OxmlElement("w:pBdr")
            for side in ("bottom", "between"):
                edge = OxmlElement("w:" + side)
                for key, value in {"val": "single", "sz": "4", "color": "777777", "space": "1"}.items():
                    edge.set(qn("w:" + key), value)
                border.append(edge)
            p._p.get_or_add_pPr().append(border)
        p.paragraph_format.keep_together = True
        p.paragraph_format.keep_with_next = follow or (
            index < count - 1
            and (count <= 8 or index < (4 if working else 1) or index == count - 2)
        )


_INLINE_BLANK_TOKEN_RE = re.compile(
    r"(?:[（(](\d+)[)）]\s*_{2,}|_{2,}(\d+)_{2,}|\[\[(\d+)\]\])"
)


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


def _passage(doc, body: str, title: str, kind: str, index: int, first: int, profile: dict, q_count: int = 0, show_label: bool = True, keep_with_questions: bool = False) -> None:
    body = unescape_literal_newlines(body)
    if kind == "reading" and show_label:
        label = chr(65 + index)
        doc.add_paragraph(label, "TOSArticle")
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

        def replace(m):
            raw_n = int(m[1] or m[2] or m[3])
            n = raw_n if already_global else first + raw_n - 1
            return f"___{n}___" if kind == "cloze" else f"({n}) __________"

        body = blank_pat.sub(replace, body)
    blocks = list(_stem_blocks(body))
    has_table_block = any(not isinstance(b, str) for b in blocks)
    if has_table_block and kind not in ("cloze", "grammar", "word_bank"):
        for b_idx, blk in enumerate(blocks):
            if not isinstance(blk, str):
                columns, data = blk
                table(doc, columns, data, [min(4.2, 17 / max(1, len(columns)))] * len(columns), centered=True)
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


def _picture(p, image_resolver: ImageResolver | None, block: dict, *, compact: bool = False, ultra_compact: bool = False) -> None:
    if image_resolver is None:
        raise ValueError("缺少题图加载器，无法嵌入图片。")
    raw = verify_image_bytes(image_resolver(block))
    max_w = 58.0 if ultra_compact else (68.0 if compact else 105.0)
    max_h = 22.0 if ultra_compact else (26.0 if compact else 50.0)
    with Image.open(BytesIO(raw)) as img:
        if img.format == "WEBP" or img.getexif().get(274, 1) != 1:
            normalized = ImageOps.exif_transpose(img)
            output = BytesIO()
            normalized.save(output, "PNG")
            raw = output.getvalue()
            img = normalized
        scale = min(max_w / img.width, max_h / img.height)
        target_w = max(10.0, min(115.0, img.width * scale))
        target_h = img.height * (target_w / img.width)
        if target_h > 95.0:
            target_w *= 95.0 / target_h
        pic = p.add_run().add_picture(BytesIO(raw), width=Mm(target_w))
        pic._inline.docPr.set("descr", block.get("alt", "题图"))
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_together = True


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
    short = area in ("lines", "working") and eff_kind != "writing"
    if profile.get("materials"):
        stem = re.sub(r"(?<!^)(?<!\n)(?=材料[一二三四五六七八九十\d]+[：:])", "\n", stem)
    if is_tf:
        stem = normalize_true_false_stem(stem)
    elif kind == "choice" and not re.search(r"[（(][\s　]*[）)]|_{2,}|[?？:：]$", stem):
        stem += "（　　）"
    if not is_tf and kind == "fill" and not parts and not re.search(r"_{2,}|[（(]\s+[）)]|\\underline", stem):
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
    for block in payload.get("content", []):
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
    for i, p in enumerate(chain):
        p.paragraph_format.keep_together = len(p.text) <= 360
        is_tail_anchor = i == len(chain) - 1 and (parts or short or kind == "writing" or keep_next_question)
        p.paragraph_format.keep_with_next = bool(
            is_tail_anchor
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
        height = essay_cell_mm(stem, direction, profile, lines)
        _essay_grid(doc, lines, height, start_cells=0)
    elif area in ("working", "lines") and (not parts or not short):
        _space(doc, lines, working=area == "working")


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
        parts = [p.strip() for p in re.split(r"(?=(?:（[1-9]\d*）|[①②③④⑤]))", text) if p.strip()]
        if len(parts) > 1:
            return parts
    return lines


def _teacher(doc, no, q, score, profile, quick, image_resolver: ImageResolver | None = None):
    answers = [_teacher_text(a) for a in q.get("answers") or []]
    payload = q.get("payload") or {}
    parts = payload.get("subparts") or []
    is_writing = q.get("qtype") == "writing"
    multi = len(answers) > 1 and (len(parts) == len(answers) or q["qtype"] == "solution")
    p = doc.add_paragraph(style="TOSAnswer")
    p.add_run(f"{no}.（{score:g} 分）").bold = True
    p.paragraph_format.keep_together = sum(map(len, answers)) <= 360
    if multi:
        p.add_run("参考答案").bold = True
        p.paragraph_format.keep_with_next = True
        for j, answer in enumerate(answers, 1):
            sub = doc.add_paragraph(style="TOSCriterion")
            if not re.match(r"^\s*[（(]\d+[)）]", answer):
                sub.add_run(f"（{j}）").bold = True
            rich_text(sub, _native(answer, profile))
            sub.paragraph_format.keep_together = True
    elif is_writing and len(answers) == 1 and (_is_english_writing(answers[0]) or "\n" in answers[0]):
        essay_lines = _split_teacher_essay_lines(answers[0])
        if len(essay_lines) > 1:
            p.add_run("参考范文").bold = True
            p.paragraph_format.keep_with_next = True
            for eline in essay_lines:
                ep = doc.add_paragraph(style="TOSCriterion")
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
            rich_text(a, _native(explanation, profile))
    if quick or q.get("options"):
        return
    rubric_meta = payload.get("rubric") or {}
    hide_auto_points = bool(rubric_meta.get("hide_auto_points"))
    methods = rubric_meta.get("methods", [])
    for i, method in enumerate(methods, 1):
        if len(methods) > 1:
            label = doc.add_paragraph(method.get("name") or f"解法 {i}", "TOSCriterion")
            label.paragraph_format.keep_with_next = True
        steps = method.get("steps") or []
        from backend.text_parser import strip_rubric_prefix
        from backend.to_material import extract_explicit_line_score
        for j, step in enumerate(steps):
            sub = doc.add_paragraph(style="TOSCriterion")
            criterion_raw = strip_rubric_prefix(_teacher_text(step["criterion"]))
            explicit = extract_explicit_line_score(criterion_raw)
            if not hide_auto_points and (explicit is None or explicit == Decimal(str(step["points"]))):
                sub.add_run(f"{step['points']:g} 分　").bold = True
            else:
                sub.add_run("•　").bold = True
            rich_text(sub, _native(criterion_raw, profile))
            sub.paragraph_format.keep_together = True
            sub.paragraph_format.keep_with_next = j < len(steps) - 1 and len(steps) <= 5


def _sections(material: dict):
    spec = material["resolved_spec"]
    if "math_items" in material:
        for i, items in groupby(material["math_items"], key=lambda q: q["section"]):
            yield spec["sections"][i], groups(items), spec["sections"][i].get("student_direction", "")
    else:
        for i, s in enumerate(spec["sections"]):
            yield s, material["paper"]["sections"][i]["groups"], material["chapters"][i]["blocks"][0]["student_direction"]


_INLINE_BLANK_ONLY_STEM_RE = re.compile(
    r"^(?:"
    r"[（(\[]\s*\d+\s*[)）\]]\s*(?:_{2,}|＿{2,})?"
    r"|第?\s*\d+\s*(?:空|题)?\s*[.．、]?"
    r"|_{2,}\s*\d*\s*_{0,}"
    r"|＿{2,}\s*\d*\s*＿{0,}"
    r"|\[\[\s*\d+\s*\]\]"
    r")$"
)


_INLINE_BLANK_WITH_CLUE_STEM_RE = re.compile(
    r"^[（(\[]\s*(\d+)\s*[)）\]]\s*(?:_{2,}|＿{2,})?\s*\(?([A-Za-z][A-Za-z'’\s\-/]{0,30})\)?$"
)

_LEADING_STEM_NO_RE = re.compile(r"^\s*(?:第\s*\d+\s*题[：:、.．\s]*|\d+\s*[.．、)）]\s*)")

_INLINE_BLANK_INSTRUCTION_STEM_RE = re.compile(
    r"^(?:"
    r"(?:用方框中所给词(?:的适当形式)?|根据(?:短文内容(?:和|与)?)?(?:中文|汉语|括号(?:内|中)?(?:所给词)?|首字母|所给词|语境|上下文|句意)?提示|请?在空白处)"
    r"[^。？！?!]{0,24}(?:填空|填写(?:单词|词语|适当(?:的)?词)?|写出(?:单词|正确形式)?|填入(?:适当(?:的)?词)?|补全)"
    r"|(?:语法填空|选词填空|完形填空|短文填空|词汇运用|单词拼写|首字母填空|方框选词|综合填空|语篇填空)"
    r"|(?:fill\s+in\s+(?:the\s+)?blank|complete\s+(?:the\s+)?blank|write\s+the\s+(?:correct\s+)?word\s+for\s+(?:the\s+)?blank)"
    r")"
    r"(?:\s*(?:第\s*)?[（(\[]?\s*(\d{1,3})\s*[)）\]]?\s*(?:空|题)?)?"
    r"(?:\s*[（(]\s*([^()（）\n]{1,36}?)\s*[)）])?"
    r"\s*[。．.!！?？]*$",
    re.I,
)

_SHARED_OPTION_BLANK_STEM_RE = re.compile(
    r"^(?:"
    r"(?:which\s+(?:sentence|option|choice|heading|title|one)\s+(?:can\s+be\s+put|best\s+fits?|fits?|goes?)\s+(?:in|into)\s*(?:the\s+)?(?:blank\s*)?[（(\[]?\s*(\d{1,3})\s*[)）\]]?)"
    r"|(?:choose\s+the\s+best\s+(?:sentence|option|choice|word|answer)\s+for\s+(?:the\s+)?(?:blank\s*)?[（(\[]?\s*(\d{1,3})\s*[)）\]]?)"
    r"|(?:[（(\[]\s*(\d{1,3})\s*[)）\]]\s*(?:_{2,}|＿{2,})?)"
    r"|(?:第?\s*(\d{1,3})\s*(?:空|题)\s*[.．、]?)"
    r"|(?:(?:选择|选出)(?:填入|放入|适合)?\s*(?:第\s*)?[（(\[]?\s*(\d{1,3})\s*[)）\]]?\s*(?:空|处)?(?:的)?(?:最佳)?(?:句子|选项|标题|一项)?)"
    r")\s*[?？。．.!！]*$",
    re.I,
)

_INLINE_OPTIONS_LINE_RE = re.compile(
    r"^(?:options?|choices?|备选项|选项)\s*[:：]\s*(.+)$",
    re.I,
)

_EMBEDDED_OPTION_LINE_RE = re.compile(r"^[A-H]\s*[.．、:：)）]\s*(.+)$")


def _passage_has_inline_blank_clue(passage: str, blank_num: str, clue: str) -> bool:
    """Return True when passage already displays an inline blank followed by the same parenthetical clue."""
    norm_clue = re.sub(r"\s+", " ", clue.strip()).lower()
    if not passage or not norm_clue:
        return False
    # Check exact blank number + (clue), e.g. "(1)____ (take)".
    num_pat = re.compile(
        rf"(?:[（(]\s*{re.escape(blank_num)}\s*[)）]\s*(?:_{{2,}}|＿{{2,}})|(?:_{{2,}}|＿{{2,}})\s*{re.escape(blank_num)}\s*(?:_{{2,}}|＿{{2,}})|\[\[\s*{re.escape(blank_num)}\s*\]\])"
        r"\s*[（(]\s*([^()（）\n]{1,36}?)\s*[)）]",
        re.IGNORECASE,
    )
    for m in num_pat.finditer(passage):
        if re.sub(r"\s+", " ", m.group(1).strip()).lower() == norm_clue:
            return True
    return False


def _is_passage_inline_blank_only(q: dict, passage: str = "") -> bool:
    """Only skip per-question student body when the question lives purely inside passage blanks."""
    stem = (q.get("stem") or "").strip()
    options = q.get("options") or []
    payload = q.get("payload") or {}
    subparts = payload.get("subparts") or []
    content = payload.get("content") or []
    if options or subparts or content:
        return False
    if not stem or _INLINE_BLANK_ONLY_STEM_RE.match(stem):
        return True
    if passage:
        m = _INLINE_BLANK_WITH_CLUE_STEM_RE.match(stem)
        if m and _passage_has_inline_blank_clue(passage, m.group(1), m.group(2)):
            return True
        if _passage_has_inline_blank(passage):
            cleaned_stem = _LEADING_STEM_NO_RE.sub("", stem).strip()
            mi = _INLINE_BLANK_INSTRUCTION_STEM_RE.match(cleaned_stem)
            if mi:
                blank_num, clue = mi.group(1), mi.group(2)
                if clue:
                    return bool(blank_num and _passage_has_inline_blank_clue(passage, blank_num, clue))
                return True
    return False


def _detect_shared_option_blanks(questions: list[dict], passage: str) -> tuple[list[str], set[int]]:
    """Detect passage-blank questions sharing an identical option pool (e.g. task_reading 5-choose-4)."""
    if not passage or not _passage_has_inline_blank(passage):
        return [], set()
    buckets: dict[tuple[str, ...], list[int]] = {}
    for qi, q in enumerate(questions):
        opts = q.get("options") or []
        payload = q.get("payload") or {}
        if len(opts) < 3 or payload.get("subparts") or payload.get("content"):
            continue
        stem = _LEADING_STEM_NO_RE.sub("", (q.get("stem") or "").strip()).strip()
        if stem and not (_INLINE_BLANK_ONLY_STEM_RE.match(stem) or _SHARED_OPTION_BLANK_STEM_RE.match(stem)):
            continue
        key = tuple(_norm_dup(re.sub(r"^[A-H]\s*[.．、)）]\s*", "", paper_text(o))) for o in opts)
        if not any(key):
            continue
        buckets.setdefault(key, []).append(qi)
    best_indices: list[int] = []
    for indices in buckets.values():
        if len(indices) >= 2 and len(indices) > len(best_indices):
            best_indices = indices
    if not best_indices:
        return [], set()
    return list(questions[best_indices[0]].get("options") or []), set(best_indices)


def _strip_embedded_shared_lines(passage: str, shared_opts: list[str], remaining_questions: list[dict]) -> str:
    """Remove raw embedded 'Options: A. ...' lines and trailing duplicated open-question lines from passage."""
    if not passage or not shared_opts:
        return passage
    norm_opts = [
        _norm_dup(re.sub(r"^[A-H]\s*[.．、)）]\s*", "", paper_text(o)))
        for o in shared_opts
    ]
    norm_opts = [n for n in norm_opts if n]
    rem_stems = {
        _norm_dup(_LEADING_STEM_NO_RE.sub("", paper_text(rq.get("stem") or "")))
        for rq in remaining_questions
        if len(_norm_dup(_LEADING_STEM_NO_RE.sub("", paper_text(rq.get("stem") or "")))) >= 10
    }
    raw_lines = unescape_literal_newlines(passage).splitlines()
    matched_opt_lines = 0
    for ln in raw_lines:
        mo = _EMBEDDED_OPTION_LINE_RE.match(ln.strip())
        if mo and _norm_dup(mo.group(1)) in norm_opts:
            matched_opt_lines += 1
    strip_standalone_opt_lines = matched_opt_lines >= 2

    kept: list[str] = []
    for ln in raw_lines:
        s = ln.strip()
        if not s:
            kept.append(ln)
            continue
        m_inline = _INLINE_OPTIONS_LINE_RE.match(s)
        if m_inline:
            norm_line = _norm_dup(m_inline.group(1))
            if sum(1 for no_opt in norm_opts if no_opt in norm_line) >= 2:
                continue
        if strip_standalone_opt_lines:
            mo = _EMBEDDED_OPTION_LINE_RE.match(s)
            if mo and _norm_dup(mo.group(1)) in norm_opts:
                continue
        if rem_stems:
            stripped_q = re.sub(r"^[（(\[]?\s*\d{1,3}\s*[)）\].．、]?\s*", "", s).strip()
            if _norm_dup(stripped_q) in rem_stems:
                continue
        kept.append(ln)
    return "\n".join(kept).strip()


def _shared_options_box(doc, options: list[str], profile: dict) -> None:
    """Render shared passage-blank options (e.g. task_reading A-E) once in a clean bordered box."""
    if not options:
        return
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
    for side, val in (("top", "60"), ("bottom", "60"), ("left", "140"), ("right", "140")):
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
    for idx, opt in enumerate(options):
        p = cell.paragraphs[0] if idx == 0 else cell.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(1 if idx < len(options) - 1 else 0)
        p.paragraph_format.line_spacing = Pt(max(13.0, profile["line_pt"] * 0.9))
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
        p.paragraph_format.keep_together = True
        p.paragraph_format.keep_with_next = idx < len(options) - 1
        letter = chr(65 + idx)
        opt_text = re.sub(rf"^{letter}\s*[.．、)）]\s*", "", paper_text(opt)).strip()
        p.add_run(f"{letter}.\u00a0").bold = True
        rich_text(p, _native(opt_text, profile))


def render_word_bytes(
    material: dict,
    audience: str,
    *,
    image_resolver: ImageResolver | None = None,
    name: str = "",
    date: str = "",
    compact: bool = False,
    ultra_compact: bool = False,
) -> bytes:
    """Render a projected material dict into editable Word (.docx) bytes."""
    if audience not in ("student", "teacher", "teacher_quick"):
        raise ValueError("这个 Word 版本不受支持。")
    spec = material["resolved_spec"]
    profile = {**print_profile(spec["base_card_id"], compact=compact, ultra_compact=ultra_compact), **(spec.get("print_profile") or {})}
    student = audience == "student"
    all_sections = list(_sections(material))
    total_q = sum(len(g["questions"]) for _, bundles, _ in all_sections for g in bundles)
    has_long = any(
        s["section_type"] in ("reading", "cloze", "writing") or g.get("passage_body")
        for s, bundles, _ in all_sections
        for g in bundles
    )
    if student and not compact and not ultra_compact and 1 <= total_q <= 8 and not has_long:
        profile["line_pt"] = max(profile["line_pt"], 24)
        profile["stem_space_pt"] = 10
    elif not student:
        # Tighter teacher edition typography avoids sparse 4-6 line orphan trailing rubric pages.
        if ultra_compact:
            profile["body_pt"] = min(profile["body_pt"], 8.5)
            profile["line_pt"] = min(profile["line_pt"], 10.8)
            profile["gap_pt"] = min(profile["gap_pt"], 0.4)
            profile["margin_y_mm"] = min(profile["margin_y_mm"], 8)
            profile["margin_x_mm"] = min(profile["margin_x_mm"], 10)
            profile["direction_pt"] = min(profile["direction_pt"], 8.0)
            profile["analysis_line_pt"] = 10.5
            profile["analysis_after_pt"] = 0.4
        elif compact:
            profile["body_pt"] = min(profile["body_pt"], 9.2)
            profile["line_pt"] = min(profile["line_pt"], 12.2)
            profile["gap_pt"] = min(profile["gap_pt"], 0.8)
            profile["margin_y_mm"] = min(profile["margin_y_mm"], 10)
            profile["direction_pt"] = min(profile["direction_pt"], 8.5)
            profile["analysis_line_pt"] = 11.8
            profile["analysis_after_pt"] = 0.6
        else:
            profile["body_pt"] = min(profile["body_pt"], 10.2)
            profile["line_pt"] = min(profile["line_pt"], 15.0)
            profile["gap_pt"] = min(profile["gap_pt"], 1.5)
            profile["margin_y_mm"] = min(profile["margin_y_mm"], 14)
            profile["direction_pt"] = min(profile["direction_pt"], 9.2)
            profile["analysis_line_pt"] = 13.5
            profile["analysis_after_pt"] = 0.8
    doc = setup_document([], "", None, exam_layout=True, unified=True)
    doc.sections[0].left_margin = doc.sections[0].right_margin = Mm(profile["margin_x_mm"])
    doc.sections[0].top_margin = doc.sections[0].bottom_margin = Mm(profile["margin_y_mm"])
    doc.core_properties.title = material["title"]
    doc.core_properties.subject = spec.get("subject_name") or "综合"
    doc.core_properties.keywords = "TutorOS/Print:1"
    _styles(doc, profile)

    title = material["title"]
    total = material.get("total_score", 0)
    header_p = doc.add_paragraph(style="TOSHeader")
    title_run = header_p.add_run(title)
    title_run.font.size = Pt(profile["title_pt"] if len(title) <= 20 or not student else 14)
    title_run.bold = False

    meta_p = doc.add_paragraph(style="TOSIdentity")
    border = OxmlElement("w:pBdr")
    edge = OxmlElement("w:bottom")
    for key, value in {"val": "single", "sz": "6", "color": "333333", "space": "5"}.items():
        edge.set(qn("w:" + key), value)
    border.append(edge)
    meta_p._p.get_or_add_pPr().append(border)
    minutes = material.get("minutes")
    has_minutes = isinstance(minutes, int) and not isinstance(minutes, bool) and 0 < minutes <= 600
    grade = str(material.get("grade") or spec.get("grade") or "").strip()
    subject_name = str(spec.get("subject_name") or "").strip()
    meta_tag = ""
    if grade and grade not in title:
        meta_tag += grade
    if subject_name and subject_name != "综合" and subject_name not in title:
        meta_tag += subject_name
    doc.core_properties.category = json.dumps(
        {"grade": grade, "minutes": minutes if has_minutes else None},
        ensure_ascii=False,
    )
    if student:
        parts = []
        if meta_tag:
            parts.append(meta_tag)
        parts.extend([f"姓名：{name or '________'}", "班级：______", "日期：________"])
        if has_minutes:
            parts.append(f"时长：{minutes}\u00a0分钟")
        parts.append(f"得分：____/{total:g}\u00a0分")
        identity = "　　".join(parts)
        run = meta_p.add_run(identity)
        run.font.size, run.bold = Pt(10), False
    else:
        label_parts = []
        if meta_tag:
            label_parts.append(meta_tag)
        label_parts.append(f"{'简答版' if audience == 'teacher_quick' else '教师版'} · 共 {total:g} 分")
        if has_minutes:
            label_parts.append(f"建议时长 {minutes} 分钟")
        label = " · ".join(label_parts)
        run = meta_p.add_run(label)
        run.font.size, run.bold = Pt(11), False

    no = section_no = 0
    for section, bundles, direction in all_sections:
        rows = [q for g in bundles for q in g["questions"]]
        if not rows:
            continue
        kind = section["section_type"]
        section_no += 1
        number = "一二三四五六七八九十"[section_no - 1] if section_no <= 10 else str(section_no)
        scores = [q.get("points_value", section["score_each"]) for q in rows]
        score_note = f"每题 {scores[0]:g} 分，" if len(set(scores)) == 1 and len(scores) > 1 else ""
        heading = doc.add_paragraph(style="TOSSection")
        heading.paragraph_format.keep_with_next = True
        first_q = dict(rows[0], section_title=section["title"], student_direction=direction or "")
        if student and section_break(kind, first_q, profile, section_no > 1):
            heading.paragraph_format.page_break_before = True
        clean_title = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", section["title"]).strip() or section["title"]
        heading.add_run(f"{number}、{clean_title}").bold = False
        points = heading.add_run(f"（{score_note}共 {sum(scores):g} 分）")
        points.bold, points.font.size = False, Pt(profile["direction_pt"])
        points._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "宋体")
        if student and direction and not _is_redundant_direction(direction, section["title"], rows):
            doc.add_paragraph(direction, "TOSDirection").paragraph_format.keep_with_next = True

        section_choice_cols = _group_choice_columns(rows) if kind == "reading" else None
        for index, group in enumerate(bundles):
            questions = group["questions"]
            passage = group.get("passage_body")
            group_choice_cols = _group_choice_columns(questions) if (kind == "reading" or passage) else section_choice_cols
            shared = passage_payload(questions[0])
            shared_opts: list[str] = []
            shared_blank_idxs: set[int] = set()
            if student and passage and kind != "cloze":
                shared_opts, shared_blank_idxs = _detect_shared_option_blanks(questions, passage)
            keep_reading_group = bool(
                student
                and kind == "reading"
                and passage
                and len(passage) <= 420
                and 1 <= len(questions) <= 2
            )
            if student and passage:
                render_passage = passage
                if shared_opts:
                    remaining_qs = [
                        q
                        for qi, q in enumerate(questions)
                        if qi not in shared_blank_idxs and not _is_passage_inline_blank_only(q, passage)
                    ]
                    render_passage = _strip_embedded_shared_lines(passage, shared_opts, remaining_qs)
                _passage(
                    doc,
                    render_passage,
                    section["title"],
                    kind,
                    index,
                    no + 1,
                    profile,
                    q_count=len(questions),
                    show_label=len(bundles) > 1,
                    keep_with_questions=keep_reading_group,
                )
            if shared and (student or image_resolver is not None):
                for block in shared.get("content", []):
                    if block.get("type") == "image":
                        _picture(doc.add_paragraph(style="TOSStem"), image_resolver, block, compact=bool(compact) or not student, ultra_compact=bool(ultra_compact))
            if student and shared_opts:
                _shared_options_box(doc, shared_opts, profile)
            if (
                student
                and kind == "cloze"
                and profile.get("cloze_grid")
                and all(not (q.get("payload") or {}).get("content") for q in questions)
                and all(len(q.get("options", [])) == 4 for q in questions)
            ):
                _cloze_grid(doc, questions, no + 1, profile)
                no += len(questions)
                continue
            for qi, q in enumerate(questions):
                no += 1
                score = q.get("points_value", section["score_each"])
                subsequent = q is not rows[0]
                q = deepcopy(q)
                q["subject_id"] = spec.get("subject_id") or material.get("subject_id")
                _scale_math(q, score)
                if not student:
                    before = len(doc.paragraphs)
                    _teacher(doc, no, q, score, profile, audience == "teacher_quick", image_resolver=image_resolver)
                    solution = doc.paragraphs[before:]
                    if len(solution) <= 9 and sum(len(p.text) for p in solution) <= 450:
                        for p in solution[:-1]:
                            p.paragraph_format.keep_with_next = True
                elif qi in shared_blank_idxs:
                    continue
                elif not (
                    passage
                    and (kind in {"translation", "grammar", "word_bank"} or _passage_has_inline_blank(passage))
                    and _is_passage_inline_blank_only(q, passage)
                ):
                    _student(
                        doc,
                        image_resolver,
                        no,
                        dict(q, section_title=section["title"], student_direction=direction or ""),
                        score if len(set(scores)) > 1 else None,
                        kind,
                        profile,
                        direction=direction or "",
                        subsequent=subsequent,
                        keep_next_question=keep_reading_group and qi < len(questions) - 1,
                        forced_columns=group_choice_cols,
                    )

    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()
