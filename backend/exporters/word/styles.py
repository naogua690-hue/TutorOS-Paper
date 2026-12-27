"""Styles for render word."""
from __future__ import annotations

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Mm, Pt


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
    for name in ("TOSCloze", "TOSChoices", "TOSEssay", "TOSWordBank", "TOSPractice", "TOSFigureWork"):
        doc.styles.add_style(name, WD_STYLE_TYPE.TABLE)
