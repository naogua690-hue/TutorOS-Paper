"""Shared for render word."""
from __future__ import annotations

import re
from backend.domain.slots import TOKEN, clue_after, number
from backend.docx_helpers import paper_text, unescape_literal_newlines
from backend.exporters.word.directions import _norm_dup
from backend.exporters.word.passages import _passage_has_inline_blank
from backend.exporters.word.rich import _native
from backend.word_rich import rich_text
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt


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
    r"^[（(\[]\s*(\d+)\s*[)）\]]\s*(?:_{2,}|＿{2,})?\s*[（(]?([A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff'’\s\-/]{0,30})[)）]?$"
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
_SINGLE_LETTER_OPTION_RE = re.compile(r"^(?:[A-H]\s*[.．、:：)）]\s*)?([A-H])$", re.I)


def _is_placeholder_shared_options(options: list[str]) -> bool:
    """Return True when every option carries no real content beyond a single A-H placeholder letter."""
    if not options:
        return False
    for opt in options:
        raw = paper_text(opt).strip()
        if not raw or not _SINGLE_LETTER_OPTION_RE.match(raw):
            return False
    return True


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


def _is_passage_inline_blank_only(q: dict, passage: str = "", *, entry=None, numbers=()) -> bool:
    """Only skip per-question student body when the question lives purely inside passage blanks."""
    stem = (q.get("stem") or "").strip()
    options = q.get("options") or []
    payload = q.get("payload") or {}
    subparts = payload.get("subparts") or []
    content = payload.get("content") or []
    if options or subparts or content:
        return False
    if entry:
        clean = _LEADING_STEM_NO_RE.sub("", stem).strip()
        marker = TOKEN.match(clean)
        if marker:
            if number(marker) not in (*numbers, entry[0]):
                return False
            rest = clean[marker.end():].strip()
            if not rest:
                return True
            if re.fullmatch(r"[（(][^()（）\n]{1,40}[)）][。.．]?", rest):
                return clue_after(clean, marker.end()) == entry[1]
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
    raw_opts = list(questions[best_indices[0]].get("options") or [])
    if _is_placeholder_shared_options(raw_opts):
        return [], set(best_indices)
    return raw_opts, set(best_indices)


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
    if not options or _is_placeholder_shared_options(options):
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
