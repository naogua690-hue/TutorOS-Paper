"""Space for render word."""
from __future__ import annotations

from backend.print_rules import ESSAY_COLUMNS
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt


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


def _essay_grid(doc, rows: int, cell_mm: float, *, start_cells: int = 0, cols: int = ESSAY_COLUMNS) -> None:
    col_count = max(1, min(40, int(cols or ESSAY_COLUMNS)))
    grid = doc.add_table(rows=0, cols=col_count, style="TOSEssay")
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
        total_cells = start_cells + r_idx * col_count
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


def _space(doc, count: int, *, working: bool = False, follow: bool = False, reuse_first: bool = False) -> None:
    for index in range(count):
        p = doc.paragraphs[0] if reuse_first and index == 0 else doc.add_paragraph()
        p.style = "TOSWorking" if working and not index else "TOSSpace" if working else "TOSLine"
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
