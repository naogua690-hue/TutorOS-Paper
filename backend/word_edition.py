"""A finished Word edition and its shared AST. Retain native formatting for Word output."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from backend.print_rules import ESSAY_COLUMNS as ESSAY_COLUMNS_DEFAULT
from backend.exam_engine.assets import AssetStore
from backend.exam_engine.ast_schema import MathNode, ParagraphBlock, TextRun
from backend.exam_engine.parsers.docx_xml import NumberingResolver, RunCoalescer, TableClassifier
from backend.exam_engine.parsers.word_package import open_document
from backend.exam_engine.renderers.ooxml_styles import native_math
from tutoros_typst.ast import LegacyWordPdfASTAdapter
from tutoros_typst.ast import schema


_LATEX = {"≈": r"\approx ", "ρ": r"\rho ", "Ω": r"\Omega ", "α": r"\alpha ", "β": r"\beta ",
          "π": r"\pi ", "μ": r"\mu ", "θ": r"\theta ", "≤": r"\le ", "≥": r"\ge ", "≠": r"\ne ",
          "−": "-", "→": r"\rightarrow ", "⟶": r"\rightarrow ", "⇌": r"\rightleftharpoons ",
          "⇒": r"\Rightarrow ", "⇐": r"\Leftarrow ", "⇔": r"\Leftrightarrow ",
          "⟹": r"\Rightarrow ", "⟸": r"\Leftarrow ", "⟺": r"\Leftrightarrow ",
          "×": r"\times ", "÷": r"\div ", "{": r"\{", "}": r"\}"}
_LATEX.update({
    "←": r"\leftarrow ", "⟵": r"\leftarrow ", "↔": r"\leftrightarrow ", "⟷": r"\leftrightarrow ",
    "↑": r"\uparrow ", "↓": r"\downarrow ",
    "γ": r"\gamma ", "δ": r"\delta ", "ε": r"\epsilon ", "ζ": r"\zeta ", "η": r"\eta ",
    "ι": r"\iota ", "κ": r"\kappa ", "λ": r"\lambda ", "ν": r"\nu ", "ξ": r"\xi ",
    "σ": r"\sigma ", "τ": r"\tau ", "υ": r"\upsilon ", "φ": r"\phi ", "χ": r"\chi ",
    "ψ": r"\psi ", "ω": r"\omega ",
    "Γ": r"\Gamma ", "Δ": r"\Delta ", "Θ": r"\Theta ", "Λ": r"\Lambda ", "Ξ": r"\Xi ",
    "Π": r"\Pi ", "Σ": r"\Sigma ", "Υ": r"\Upsilon ", "Φ": r"\Phi ", "Ψ": r"\Psi ",
    "ℝ": r"\mathbb{R}", "ℤ": r"\mathbb{Z}", "ℕ": r"\mathbb{N}", "ℚ": r"\mathbb{Q}",
    "ℂ": r"\mathbb{C}", "ℙ": r"\mathbb{P}", "𝔼": r"\mathbb{E}",
})
_BLACKBOARD_CHARS = frozenset("ℝℤℕℚℂℙ𝔼")


def _equation(node):
    """Reverse the structural OMML emitted by math_omml without editing the Word XML."""
    tag = node.tag.split("}")[-1]

    def part(name):
        child = node.find(qn("m:" + name))
        if child is None:
            raise ValueError("公式结构不完整。")
        return _equation(child)

    if tag == "r":
        value = "".join(t.text or "" for t in node.findall(qn("m:t")))
        if value and not value.strip("＿"):
            return r"\text{" + value + "}"
        if value and all(c in _BLACKBOARD_CHARS for c in value):
            return "".join(_LATEX[c] for c in value)
        scr = node.find(qn("m:rPr") + "/" + qn("m:scr"))
        if scr is not None:
            scr_val = scr.get(qn("m:val"))
            if scr_val == "script" and value:
                return r"\mathcal{" + value + "}"
            if scr_val == "double-struck" and value:
                return r"\mathbb{" + value + "}"
        style = node.find(qn("m:rPr") + "/" + qn("m:sty"))
        if value in _LATEX and scr is None and (style is None or style.get(qn("m:val")) == "p"):
            return _LATEX[value]
        if style is not None:
            sty_val = style.get(qn("m:val"))
            if sty_val == "b" and value and not any(c in value for c in r"\{}$#"):
                return r"\mathbf{" + value + "}"
            if sty_val == "i" and value and not any(c in value for c in r"\{}$#"):
                return r"\mathit{" + value + "}"
            if sty_val == "p":
                # OMML uses identical upright runs for units and function names (e.g. min).
                # Preserve that typography without guessing a LaTeX command from the text.
                if value in _LATEX:
                    return _LATEX[value]
                if any(c.isalpha() for c in value) and not any(c in value for c in r"\{}$#"):
                    return r"\mathrm{" + value + "}"
        return _LATEX.get(value, value)
    if tag in ("oMath", "oMathPara", "e", "num", "den", "deg", "sub", "sup"):
        return "".join(_equation(c) for c in node if not c.tag.endswith("Pr"))
    if tag in ("sSub", "sSup", "sSubSup"):
        base_node = node.find(qn("m:e"))
        base_raw = "".join(t.text or "" for t in base_node.iter(qn("m:t"))) if base_node is not None else ""
        if tag in ("sSup", "sSubSup") and base_raw in ("⟶", "⟵"):
            cmd = r"\xrightarrow" if base_raw == "⟶" else r"\xleftarrow"
            sub_part = "[" + part("sub") + "]" if tag == "sSubSup" else ""
            return cmd + sub_part + "{" + part("sup") + "}"
        return (part("e") + ("_{" + part("sub") + "}" if tag != "sSup" else "")
                + ("^{" + part("sup") + "}" if tag != "sSub" else ""))
    if tag == "f":
        return r"\frac{" + part("num") + "}{" + part("den") + "}"
    if tag == "rad":
        degree = part("deg") if node.find(qn("m:deg")) is not None else ""
        return r"\sqrt" + ("[" + degree + "]" if degree else "") + "{" + part("e") + "}"
    if tag == "box":
        return "{" + part("e") + "}"
    if tag == "bar":
        pos = node.find(qn("m:barPr") + "/" + qn("m:pos"))
        cmd = r"\overline" if pos is not None and pos.get(qn("m:val")) == "top" else r"\underline"
        return cmd + "{" + part("e") + "}"
    if tag == "acc":
        chr_node = node.find(qn("m:accPr") + "/" + qn("m:chr"))
        cmd = r"\vec" if chr_node is not None and chr_node.get(qn("m:val")) == "⃗" else r"\hat"
        return cmd + "{" + part("e") + "}"
    if tag == "d":
        props = node.find(qn("m:dPr"))
        bounds = {c.tag: c.get(qn("m:val"), "") for c in props} if props is not None else {}
        left, right = bounds.get(qn("m:begChr"), "("), bounds.get(qn("m:endChr"), ")")
        if left == "{" and not right:
            return part("e").replace("{matrix}", "{cases}")
        return left + part("e") + right
    if tag == "m":
        rows = ["&".join(_equation(cell) for cell in row.findall(qn("m:e"))) for row in node.findall(qn("m:mr"))]
        return r"\begin{matrix}" + r"\\".join(rows) + r"\end{matrix}"
    raise ValueError("外部公式结构不受支持。")


class _EditionRuns(RunCoalescer):
    def read(self, paragraph):
        nodes = super().read(paragraph)
        for node in nodes:
            if isinstance(node, TextRun) and "\t" in node.text:
                # Typst gives literal tab characters zero width.
                node.text = node.text.replace("\t", "　　　")
            elif isinstance(node, MathNode) and node.raw_omml and not node.latex:
                try:
                    node.latex = _equation(native_math(node.raw_omml))
                except ValueError:
                    # Keep the adapter's original fallback for external, unsupported Word objects.
                    pass
        return nodes


@dataclass
class WordEdition:
    ast: schema.UniversalRenderAST
    document: object
    native_blocks: dict
    native_title: object | None = None

    def word(self):
        """Write selected AST blocks in order, retaining fields, styles, native math and images."""
        body=self.document.element.body
        for element in list(body):
            if element.tag!=qn("w:sectPr"):
                body.remove(element)
        if self.native_title is not None:
            body.insert_element_before(self.native_title, "w:sectPr")
        emitted=set()
        for section in self.ast.sections:
            for block in section.children:
                element,original=self.native_blocks[id(block)]
                if original!=block.model_dump():
                    raise ValueError("请在卷稿中修改内容，然后重新生成排版。")
                if element not in emitted:
                    body.insert_element_before(element,"w:sectPr")
                    emitted.add(element)
        stream=BytesIO()
        self.document.save(stream)
        return stream.getvalue()


def read_edition(raw,assets,title=""):
    doc,_=open_document(BytesIO(raw))
    reader=_EditionRuns(AssetStore(assets))
    numbering=NumberingResolver(doc)
    tables=TableClassifier(reader)
    adapter=LegacyWordPdfASTAdapter()
    children,bindings=[],{}
    header_title = title.strip() or doc.core_properties.title or "教学材料"
    native_title = None
    native_identity = False
    printed = doc.core_properties.keywords == "TutorOS/Print:1"
    header_grade = None
    header_minutes = None
    essay_cells_cursor = 0
    if printed:
        header_title = doc.core_properties.title or header_title
        try:
            import json
            cat_data = json.loads(doc.core_properties.category or "{}")
            if isinstance(cat_data, dict):
                g_val = str(cat_data.get("grade") or "").strip()
                header_grade = g_val or None
                m_val = cat_data.get("minutes")
                if isinstance(m_val, int) and not isinstance(m_val, bool) and 0 < m_val <= 600:
                    header_minutes = m_val
        except (ValueError, TypeError):
            pass
    for element in doc.element.body:
        if element.tag==qn("w:sectPr"):
            continue
        blocks=[]
        role = ""
        if element.tag == qn("w:tbl") and printed and getattr(Table(element, doc).style, "style_id", "") == "TOSEssay":
            grid = Table(element, doc)
            col_count = len(grid.columns) if len(grid.columns) > 0 else ESSAY_COLUMNS_DEFAULT
            writing_rows = [tr for tr in grid._tbl.tr_lst if len(tr.tc_lst) == col_count]
            row_count = len(writing_rows) if writing_rows else len(grid.rows)
            row_h_mm = 7.0
            try:
                first_tr = writing_rows[0] if writing_rows else grid.rows[0]._tr
                tr_h = first_tr.find("./" + qn("w:trPr") + "/" + qn("w:trHeight"))
                if tr_h is not None and tr_h.get(qn("w:val")):
                    row_h_mm = round(int(tr_h.get(qn("w:val"))) / 56.6929, 2)
                else:
                    row_h_mm = round(grid.rows[0].height.mm, 2)
            except (AttributeError, IndexError, ValueError, TypeError):
                row_h_mm = 7.0
            child = schema.TableBlock(
                essay_rows=row_count,
                essay_columns=col_count,
                essay_cell_mm=max(1.0, min(15.0, row_h_mm)),
                essay_start_cells=essay_cells_cursor,
            )
            essay_cells_cursor += row_count * col_count
            children.append(child)
            bindings[id(child)] = (element, child.model_dump())
            continue
        # Reset essay milestone counter when leaving a single essay (split halves are only separated by an empty page-break TOSSpace).
        if element.tag == qn("w:p"):
            _p_chk = Paragraph(element, doc)
            _is_split_spacer = (
                printed
                and getattr(_p_chk.style, "style_id", "") == "TOSSpace"
                and not _p_chk.text.strip()
                and bool(_p_chk.paragraph_format.page_break_before)
            )
            if not _is_split_spacer:
                essay_cells_cursor = 0
        else:
            essay_cells_cursor = 0
        if element.tag == qn("w:tbl") and printed and getattr(Table(element, doc).style, "style_id", "") == "TOSWordBank":
            cell_paras = Table(element, doc).rows[0].cells[0].paragraphs
            inlines = []
            for p_idx, cell_para in enumerate(cell_paras):
                if p_idx:
                    inlines.append(schema.LineBreak())
                inlines.extend(
                    adapter._inlines(
                        [node.model_dump(mode="json") for node in reader.read(cell_para)]
                    )
                )
            first_align = cell_paras[0].alignment if cell_paras else None
            box_align = "left" if first_align == WD_ALIGN_PARAGRAPH.LEFT else "center"
            child = schema.TableBlock(
                rows=[[schema.TableCell(align=box_align, inlines=inlines)]],
                repeat_header=False,
            )
            children.append(child)
            bindings[id(child)] = (element, child.model_dump())
            continue
        if element.tag==qn("w:tbl") and printed and getattr(Table(element,doc).style,"style_id","") in ("TOSCloze", "TOSChoices", "TOSPractice", "TOSFigureWork"):
            # Keep the native four columns as a table; legacy table sniffing would flatten them.
            rows = [[schema.TableCell(inlines=adapter._inlines(
                [node.model_dump(mode="json") for node in reader.read(cell.paragraphs[0])]))
                     for cell in row.cells] for row in Table(element,doc).rows]
            table = Table(element, doc)
            style = table.style.style_id
            height = table.rows[0].height if style == "TOSPractice" and rows else None
            work_lines = len(table.cell(0, 1).paragraphs) if style == "TOSFigureWork" else 0
            child = schema.TableBlock(rows=rows, figure_work_lines=work_lines, cloze_grid=style == "TOSCloze",
                choice_grid=style == "TOSChoices", practice_mm=round(height.mm, 1) if height else 0,
                repeat_header=False)
            children.append(child)
            bindings[id(child)] = (element, child.model_dump())
            continue
        if element.tag==qn("w:tbl"):
            table=tables.read(Table(element,doc))
            blocks=([ParagraphBlock(inlines=[TextRun(text=o.label+". "),*o.inlines]) for o in table]
                    if isinstance(table,list) else [table])
        elif element.tag==qn("w:p"):
            para=Paragraph(element,doc)
            inlines=reader.read(para)
            if printed and (style := getattr(para.style, "style_id", "")).startswith("TOS"):
                role = style[3:]
            # Typst draws the header itself. Keep the native title for Word, including draft warnings.
            if (not children and native_title is None and getattr(para.style, "style_id", "") == "Title"
                    and para.text.strip() and all(isinstance(node, TextRun) for node in inlines)
                    and (not title.strip() or para.text.strip().endswith(header_title))):
                header_title = para.text.strip()
                native_title = element
                continue
            if not children and para.text.lstrip().startswith(("姓名：", "姓名:")) and "班级" in para.text:
                native_identity = True
            label=numbering.label(para)
            if label:
                inlines.insert(0,TextRun(text=label+" "))
            blocks=[ParagraphBlock(inlines=inlines)]
        converted=[node for block in blocks for node in adapter._blocks(block.model_dump(mode="json"))]
        # A blank line, native section break or other Word object still occupies a position.
        for child in converted or [schema.ParagraphBlock(inlines=[])]:
            if printed and isinstance(child, schema.TableBlock) and element.tag == qn("w:tbl"):
                rows = Table(element, doc).rows
                child.keep_next = bool(rows and len(rows) <= 7 and all(
                    c.paragraphs[-1].paragraph_format.keep_with_next for c in rows[-1].cells
                ))
                if child.keep_next:
                    for row in child.headers + child.rows:
                        for cell in row:
                            cell.align = "center"
            if role and isinstance(child, schema.ParagraphBlock):
                # Preserve run boundaries. The legacy reader joins the first form label to the title.
                if role in ("Header", "Section") and len(para.runs) == 2:
                    child.inlines = [schema.TextRun(text=run.text) for run in para.runs]
                child.print_role = role
                child.page_break_before = bool(para.paragraph_format.page_break_before)
                child.keep_next = bool(para.paragraph_format.keep_with_next)
                if para.alignment == 1 and any(isinstance(n, schema.InlineImage) for n in child.inlines):
                    child.align = "center"
            children.append(child)
            bindings[id(child)]=(element,child.model_dump())
    if not children and native_title is not None:
        placeholder = schema.ParagraphBlock(inlines=[])
        children.append(placeholder)
        bindings[id(placeholder)] = (native_title, placeholder.model_dump())
        native_title = None
    measures = None
    if printed:
        # The native styles are the single source for both print targets.
        try:
            sec = doc.sections[0]
            measures = schema.PrintMeasures(x_mm=round(sec.left_margin.mm, 2), y_mm=round(sec.top_margin.mm, 2),
                answer_mm=round(doc.styles["TOSLine"].paragraph_format.line_spacing.mm, 2),
                title_pt=doc.styles["TOSHeader"].font.size.pt, section_pt=doc.styles["TOSSection"].font.size.pt,
                article_pt=doc.styles["TOSArticle"].font.size.pt)
        except (AttributeError, KeyError, IndexError, ValueError):
            measures = schema.PrintMeasures()
    ast=schema.UniversalRenderAST(document_id=sha256(raw).hexdigest()[:16],
        header=schema.DocumentHeader(title=header_title,subject=doc.core_properties.subject if printed else "",
             grade=header_grade, duration_minutes=header_minutes,
             show_student_info_bar=not (native_identity or printed), integrated_header=printed, print_measures=measures),
        sections=[schema.SectionBlock(number="",title="",children=children)])
    return WordEdition(ast,doc,bindings,native_title)


def render_saved_word(raw):
    with TemporaryDirectory(prefix="tutoros-edition-") as folder:
        return read_edition(raw,Path(folder)).word()
