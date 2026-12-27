"""Editable practice rows. The row height is a minimum, never a clipping box."""
import re

from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.shared import Mm, Pt

from backend.docx_helpers import paper_text
from backend.exporters.word.rich import _native
from backend.word_rich import rich_text


def practice_grid(doc, questions, first, grid, profile, variable_scores):
    columns = grid.columns
    if columns == 4 and len(questions) in (3, 6, 9):
        columns = 3
    table = doc.add_table(rows=0, cols=columns, style="TOSPractice")
    table.autofit = False
    section = doc.sections[0]
    width = (section.page_width - section.left_margin - section.right_margin) // columns
    for col in table.columns:
        col.width = width
    for offset, q in enumerate(questions):
        if offset % columns == 0:
            row = table.add_row()
            row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
            row.height = Mm(grid.height_mm)
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for cell in row.cells:
                cell.width = width
        p = row.cells[offset % columns].paragraphs[0]
        fmt = p.paragraph_format
        fmt.space_before, fmt.space_after = Pt(2), Pt(0)
        fmt.line_spacing = Pt(profile["body_pt"] * 1.35)
        fmt.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
        fmt.keep_together = True
        score = f"（{q['points_value']:g} 分）" if variable_scores else ""
        p.add_run(f"{first + offset}.\u00a0{score}").bold = True
        text = paper_text(q["stem"]).strip()
        if columns >= 3 and not re.search(r"[_＿]{2,}|[（(]\s*[）)]|[=＝]\$?$", text):
            text += " ____"
        rich_text(p, _native(text, profile), blank_width=5)
