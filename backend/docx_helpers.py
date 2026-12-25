"""Clean Word, table, math, and layout helpers decoupled from legacy TutorOS DB/prep modules."""
from decimal import Decimal, ROUND_HALF_UP
import re
import unicodedata

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from backend.word_rich import _MARKUP, rich_text


_EDITOR_NOTE = re.compile(
    r"^\s*[（(]?(?:命题(?:说明|备注|意图)|审题(?:说明|备注)|审阅备注|教师备注|教学提示|"
    r"(?:AI|模型)(?:说明|备注|审阅)|生成说明)\s*[:：]",
    re.I,
)

_OPTION_TERM = r"(?:\([A-Za-z0-9.+*^ -]+\)|[A-Za-z0-9]+(?:\^-?\d+)?)"

LITERAL_NEWLINE_RE = re.compile(r"(?<!\\)\\n(?![A-Za-z])")


def unescape_literal_newlines(text: str) -> str:
    """Restore double-escaped literal '\\n' into real newlines while preserving LaTeX commands (\\ne, \\neq, \\nu, \\nabla, \\newline) and '\\\\n'."""
    raw = str(text or "")
    if "\\n" not in raw:
        return raw
    return LITERAL_NEWLINE_RE.sub("\n", raw)


def paper_text(text: str) -> str:
    """Remove standalone editorial notes while keeping the author's task and examples."""
    cleaned = unescape_literal_newlines(text)
    return "\n".join(line for line in cleaned.splitlines() if not _EDITOR_NOTE.match(line)).strip()


def shade(element, fill: str = "F1F5F9"):
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    element.append(shading)


def setup_document(names, target_date, duration_minutes, *, exam_layout: bool = False, unified: bool = False):
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2 if exam_layout else 1.8)
    section.left_margin = section.right_margin = Cm(2.2 if exam_layout else 1.9)
    section.header_distance = section.footer_distance = Cm(0.8)
    for style_name, size in (("Normal", 10.5), ("Title", 16), ("Heading 1", 12), ("Heading 2", 11)):
        style = doc.styles[style_name]
        style.font.name = "黑体" if exam_layout and style_name != "Normal" else "Times New Roman"
        if unified:
            size = {"Normal": 12, "Heading 1": 14, "Heading 2": 12}.get(style_name, size)
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        fonts = style._element.get_or_add_rPr().get_or_add_rFonts()
        fonts.set(qn("w:eastAsia"), "黑体" if exam_layout and style_name != "Normal" else "宋体")
        for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn("w:" + attribute), None)
        style.paragraph_format.line_spacing = 1.15 if style_name == "Normal" else 1.25
        style.paragraph_format.space_after = Pt(2 if style_name == "Normal" else 5)
        if exam_layout:
            properties = style._element.get_or_add_pPr()
            if properties.numPr is not None:
                properties.remove(properties.numPr)
            if style_name == "Normal":
                style.paragraph_format.line_spacing = 1.27
                style.paragraph_format.space_before = style.paragraph_format.space_after = Pt(3)
        if style_name != "Normal":
            style.font.bold = True
            style.paragraph_format.keep_with_next = True
            style.paragraph_format.space_before = Pt(8)
        if style_name == "Title":
            for border in list(style._element.get_or_add_pPr().findall(qn("w:pBdr"))):
                border.getparent().remove(border)
    header = section.header.paragraphs[0]
    header.text = "　".join(
        part
        for part in (
            f"学生：{'、'.join(names)}" if names else "",
            str(target_date or ""),
            f"{duration_minutes} 分钟" if duration_minutes and not exam_layout else "",
        )
        if part
    )
    for run in header.runs:
        run.font.size = Pt(8)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if exam_layout:
        footer.add_run("第 ")
    fields = (("PAGE", " 页 / 共 "), ("NUMPAGES", " 页"))
    for code, tail in fields if exam_layout else (("PAGE", ""),):
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), code)
        footer._p.append(field)
        if tail:
            footer.add_run(tail)
    doc.core_properties.author = "TutorOS Paper"
    doc.core_properties.title = "试卷"
    return doc


def table(doc, headers, rows, widths=None, *, compact: bool = False, centered: bool = False):
    result = doc.add_table(rows=1, cols=len(headers))
    result.autofit = False
    result.style = "Table Grid"
    if centered:
        result.alignment = WD_TABLE_ALIGNMENT.CENTER
    if widths:
        for column, width in zip(result.columns, widths):
            column.width = Cm(width)
    for index, label in enumerate(headers):
        cell = result.rows[0].cells[index]
        if centered:
            rich_text(cell.paragraphs[0], label, bold=True)
        else:
            cell.text = label
        shade(cell._tc.get_or_add_tcPr())
        for run in cell.paragraphs[0].runs:
            run.bold = True
    repeat = OxmlElement("w:tblHeader")
    result.rows[0]._tr.get_or_add_trPr().append(repeat)
    for row in rows:
        for index, text in enumerate(row):
            if index == 0:
                cells = result.add_row().cells
            rich_text(cells[index].paragraphs[0], str(text))
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement("w:" + edge)
        for key, value in (("val", "single"), ("sz", "4"), ("color", "D9D9D9")):
            border.set(qn("w:" + key), value)
        borders.append(border)
    result._tbl.tblPr.append(borders)
    keep_whole = len(rows) <= 8
    for r_idx, row in enumerate(result.rows):
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for index, cell in enumerate(row.cells):
            if widths:
                cell.width = Cm(widths[index])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            margins = OxmlElement("w:tcMar")
            for edge in ("top", "bottom", "left", "right"):
                item = OxmlElement("w:" + edge)
                item.set(qn("w:w"), "45" if compact and edge in ("top", "bottom") else "90")
                item.set(qn("w:type"), "dxa")
                margins.append(item)
            cell._tc.get_or_add_tcPr().append(margins)
            for paragraph in cell.paragraphs:
                if centered:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.paragraph_format.space_before = Pt(0)
                paragraph.paragraph_format.space_after = Pt(0 if compact else 3)
                if keep_whole and r_idx < len(result.rows) - 1:
                    paragraph.paragraph_format.keep_with_next = True
                if compact:
                    paragraph.paragraph_format.line_spacing = 1.05
    spacer = doc.add_paragraph()
    spacer.paragraph_format.line_spacing = Pt(3)
    spacer.paragraph_format.space_after = Pt(3)
    return result


def _table_row(line: str):
    spans = list(_MARKUP.finditer(line))
    boundaries = [
        match.start()
        for match in re.finditer(r"(?<!\\)\|", line)
        if not any(span.start() <= match.start() < span.end() for span in spans)
    ]
    if not boundaries:
        return []
    edges = [-1, *boundaries, len(line)]
    cells = [line[left + 1 : right].strip() for left, right in zip(edges, edges[1:])]
    return cells[int(not cells[0]) : len(cells) - int(not cells[-1])]


def _split_outside_brackets(text: str, sep_pattern: str) -> list[str]:
    """Split text on sep_pattern only when bracket nesting depth is zero."""
    parts: list[str] = []
    start = 0
    depth = 0
    sep_re = re.compile(sep_pattern)
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "（(【[":
            depth += 1
            i += 1
            continue
        if ch in "）)】]":
            depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0:
            m = sep_re.match(text, i)
            if m:
                chunk = text[start:i].strip()
                if chunk:
                    parts.append(chunk)
                i = m.end()
                start = i
                continue
        i += 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _pseudo_table_row(line: str) -> list[str]:
    """Parse tab-, fullwidth-space (\\u3000), or multi-space-aligned pseudo-table lines."""
    raw = str(line or "").strip()
    if not raw or "|" in raw:
        return []
    if "\t" in raw:
        cells = _split_outside_brackets(raw, r"\t+")
    elif "\u3000" in raw:
        cells = _split_outside_brackets(raw, r"[\u3000]+")
    elif re.search(r"[ ]{2,}", raw):
        cells = _split_outside_brackets(raw, r"[ ]{2,}")
    else:
        return []
    return cells if 2 <= len(cells) <= 8 else []


def _stem_blocks(text: str):
    lines = text.splitlines()
    pending = []
    index = 0
    while index < len(lines):
        header = _table_row(lines[index])
        separator = _table_row(lines[index + 1]) if header and index + 1 < len(lines) else []
        if (
            len(separator) == len(header)
            and separator
            and all(re.fullmatch(r":?-{3,}:?", cell) for cell in separator)
        ):
            end = index + 2
            rows = []
            while end < len(lines) and len(row := _table_row(lines[end])) == len(header):
                rows.append(row)
                end += 1
            if rows:
                if pending:
                    yield "\n".join(pending)
                    pending = []
                yield header, rows
                index = end
                continue
        # Headerless pipe tables: 2+ consecutive '|' rows with matching column count >= 2
        if header and 2 <= len(header) <= 10 and "|" in lines[index]:
            end = index + 1
            h_rows = []
            while end < len(lines) and "|" in lines[end]:
                row = _table_row(lines[end])
                if len(row) != len(header) or (row and all(re.fullmatch(r":?-{3,}:?", c) for c in row)):
                    break
                h_rows.append(row)
                end += 1
            if h_rows:
                if pending:
                    yield "\n".join(pending)
                    pending = []
                yield header, h_rows
                index = end
                continue
        p_header = _pseudo_table_row(lines[index])
        if p_header:
            end = index + 1
            p_rows = []
            while end < len(lines) and len(prow := _pseudo_table_row(lines[end])) == len(p_header):
                p_rows.append(prow)
                end += 1
            if len(p_rows) >= 2 and any(re.search(r"\d", cell) for r in p_rows for cell in r):
                if pending:
                    yield "\n".join(pending)
                    pending = []
                yield p_header, p_rows
                index = end
                continue
        pending.append(lines[index])
        index += 1
    if pending:
        yield "\n".join(pending)


def _question_parts(stem: str, parts: list):
    """Drop repeated trailing questions while carrying any original condition into its scored part."""
    if not parts:
        return stem, parts

    def normalized(text):
        return re.sub(r"[\s。；;？?]", "", unicodedata.normalize("NFKC", text))

    labels = list(re.finditer(r"(?<![^\s。；;])[（(]([1-9]\d*)[）)]\s*", stem))
    for start, label in enumerate(labels):
        suffix = labels[start:]
        if [int(match[1]) for match in suffix] != list(range(1, len(parts) + 1)):
            continue
        printed = []
        for index, (part, marker) in enumerate(zip(parts, suffix)):
            end = suffix[index + 1].start() if index + 1 < len(suffix) else len(stem)
            original = stem[marker.end() : end].strip().rstrip("；;")
            scored = part["text"]
            if normalized(original) == normalized(scored):
                printed.append(part)
                continue
            case = re.fullmatch(
                r"(?:若|如果)([^，,\n]+?)(?:共有|有)\s*(?:\$\d+\$|\d+)\s*(?:名|位|个)"
                r"([^，,\n]+)[，,]\s*(估计|求|计算)其中(.+)",
                original,
            )
            if case and normalized(scored) == normalized(case[3] + case[1] + case[2] + "中" + case[4]):
                printed.append({**part, "text": original})
                continue
            break
        else:
            return stem[: label.start()].rstrip(), printed
    return stem, parts


def _number(value: Decimal):
    return int(value) if value == int(value) else float(value)


def _scale_step_points(points_list, old, new):
    raw = [p * new / old for p in points_list]
    if new * 2 != int(new * 2):
        values = [r.quantize(Decimal(".0001"), rounding=ROUND_HALF_UP) for r in raw]
        values[values.index(max(values))] += new - sum(values)
        return values
    unit = Decimal("1") if new == int(new) and int(new) >= len(points_list) else Decimal("0.5")
    scaled_units = [r / unit for r in raw]
    floored = [int(u) for u in scaled_units]
    rem = int(new / unit) - sum(floored)
    if rem > 0:
        order = sorted(range(len(raw)), key=lambda i: (scaled_units[i] - floored[i], raw[i]), reverse=True)
        for i in order[:rem]:
            floored[i] += 1
    elif rem < 0:
        order = sorted(range(len(raw)), key=lambda i: (scaled_units[i] - floored[i], raw[i]))
        for i in order[:-rem]:
            if floored[i] > 0:
                floored[i] -= 1
    return [Decimal(f) * unit for f in floored]


def _scale_math(item, value):
    new = Decimal(str(value))
    payload = item["payload"] = item.get("payload") or {}
    rubric = payload.get("rubric") or {}
    parts = payload.get("subparts") or []
    item["points_value"] = _number(new)
    if not rubric and not any(p.get("points") is not None for p in parts):
        return

    def positive(n):
        if type(n) not in (int, float) or not 0 < n <= 10000:
            raise ValueError
        return Decimal(str(n))

    try:
        old = positive(payload.get("points_value", rubric.get("max_points")))
        grouped = []
        if rubric:
            if positive(rubric.get("max_points", _number(old))) != old or not rubric.get("methods"):
                raise ValueError
            for method in rubric["methods"]:
                steps = method["steps"]
                if not all(isinstance(s.get("criterion"), str) and s["criterion"].strip() for s in steps):
                    raise ValueError
                grouped.append(steps)
        if any(p.get("points") is not None for p in parts):
            grouped.append(parts)
        for rows in grouped:
            if sum(positive(row["points"]) for row in rows) != old:
                raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        payload.pop("rubric", None)
        for p in parts:
            p.pop("points", None)
        payload["score_warning"] = "原分缺失或评分分值冲突，已隐藏分步评分，请核对。"
        return
    for rows in grouped:
        values = _scale_step_points([positive(row["points"]) for row in rows], old, new)
        for row, points in zip(rows, values):
            row["points"] = _number(points)
    payload["points_value"] = _number(new)
    if rubric:
        rubric["max_points"] = _number(new)


def groups(rows):
    result = []
    for q in rows:
        pid = q.get("passage_id")
        if not pid or not result or result[-1]["passage_id"] != pid:
            result.append({"passage_id": pid, "passage_body": q.get("passage_body") or "", "questions": []})
        result[-1]["questions"].append(q)
    return result


def normalize_option(text, *, chemistry: bool = False):
    if not isinstance(text, str) or "$" in text:
        return text
    source = text.strip()
    if re.match(r"^\\(?:[dt]?frac|sqrt|ce|mathrm)\b", source) and not re.search(r"[\u3400-\u9fff]", source):
        return "$" + source + "$"
    formula = source.translate(str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789"))
    molecule = r"(?:[A-Z][a-z]?(?:\d+|_\{?\d+\}?)?|\(|\)\d*)+"
    multiple_elements = len(re.findall(r"[A-Z]", formula)) > 1
    if (
        re.fullmatch(molecule + r"(?:\^\{?\d*[+-]\}?)?", formula)
        and (
            chemistry
            and (multiple_elements or re.search(r"[0-9^a-z]", formula))
            or multiple_elements
            and re.search(r"\d", formula)
        )
    ):
        return r"$\ce{" + formula + "}$"
    if match := re.fullmatch(r"(?:√|sqrt)\s*(\d+(?:\.\d+)?|[a-zA-Z]|\([A-Za-z0-9.+*^ -]+\))", source):
        return r"$\sqrt{" + match[1].removeprefix("(").removesuffix(")") + "}$"
    if re.fullmatch(rf"{_OPTION_TERM}\s*/\s*{_OPTION_TERM}", source):
        top, bottom = (part.strip().removeprefix("(").removesuffix(")") for part in source.split("/"))
        if bottom == "0" or bottom.startswith("0"):
            return text
        top, bottom = (re.sub(r"\^(-?\d+)", r"^{\1}", part) for part in (top, bottom))
        if not any(re.search(r"[a-zA-Z]{2,}", part) for part in (top, bottom)):
            return r"$\frac{" + top + "}{" + bottom + "}$"
    if re.fullmatch(r"[a-zA-Z0-9]+\^-?\d+", source):
        return "$" + re.sub(r"\^(-?\d+)", r"^{\1}", source) + "$"
    return text


from backend.math_omml import normalize_degree_notation


def normalize_math(value):
    if type(value) in (int, float):
        return str(value)
    if not isinstance(value, str):
        return value
    value = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "^" + unicodedata.normalize("NFKC", m[0]), value)
    value = unicodedata.normalize("NFKC", value.strip()).strip("$").strip()
    value = re.sub(r"\^(?:\{\\circ\}|\\circ)", "°", value)
    for old, new in (
        (r"\left", ""),
        (r"\right", ""),
        (r"\cdot", "*"),
        (r"\times", "*"),
        (r"\div", "/"),
        ("−", "-"),
        ("×", "*"),
        ("÷", "/"),
        (r"\leq", "<="),
        (r"\geq", ">="),
        (r"\le", "<="),
        (r"\ge", ">="),
        ("≤", "<="),
        ("≥", ">="),
        (r"\,", ""),
    ):
        value = value.replace(old, new)
    while True:
        updated = re.sub(r"\\(?:frac|dfrac|tfrac)\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", value)
        updated = re.sub(r"\\sqrt\{([^{}]+)\}", r"sqrt(\1)", updated)
        if updated == value:
            break
        value = updated
    value = re.sub(r"\\(?:frac|dfrac|tfrac)([A-Za-z0-9])([A-Za-z0-9])", r"(\1)/(\2)", value)
    value = re.sub(r"\|([^|]+)\|", r"abs(\1)", value)
    return re.sub(r"\s+", "", value.replace("{", "(").replace("}", ")"))
