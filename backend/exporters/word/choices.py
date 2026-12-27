"""Choices for render word."""
from __future__ import annotations

import re
from backend.docx_helpers import paper_text
from backend.exporters.word.rich import _native
from backend.word_rich import rich_text
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.shared import Pt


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
