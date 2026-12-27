"""Clean Word (.docx) renderer extracted from TutorOS print_document, decoupled from SQLite."""
from __future__ import annotations

from backend.exporters.word.assembly import render_word_bytes
from backend.exporters.word.choices import (
    _choice_columns,
    _choice_grid,
    _cloze_grid,
    _group_choice_columns,
)
from backend.exporters.word.common import ImageResolver, filename
from backend.exporters.word.directions import _is_redundant_direction, _norm_dup
from backend.exporters.word.images import _picture
from backend.exporters.word.passages import (
    _INLINE_BLANK_TOKEN_RE,
    _WORD_BANK_LINE_RE,
    _format_word_bank_items,
    _passage,
    _passage_has_inline_blank,
    _strip_leading_passage_label,
    _word_bank_box,
)
from backend.exporters.word.rich import (
    _BARE_LATEX_CMD_RE,
    _BARE_LATEX_SPAN_RE,
    _RANGE_WRAP_RE,
    _keep_ranges_together,
    _native,
    _wrap_bare_latex,
)
from backend.exporters.word.sections import _sections
from backend.exporters.word.shared import (
    _EMBEDDED_OPTION_LINE_RE,
    _INLINE_BLANK_INSTRUCTION_STEM_RE,
    _INLINE_BLANK_ONLY_STEM_RE,
    _INLINE_BLANK_WITH_CLUE_STEM_RE,
    _INLINE_OPTIONS_LINE_RE,
    _LEADING_STEM_NO_RE,
    _SHARED_OPTION_BLANK_STEM_RE,
    _detect_shared_option_blanks,
    _is_passage_inline_blank_only,
    _passage_has_inline_blank_clue,
    _shared_options_box,
    _strip_embedded_shared_lines,
)
from backend.exporters.word.space import _essay_grid, _set_cell_borders, _space
from backend.exporters.word.student import _student
from backend.exporters.word.styles import _styles
from backend.exporters.word.teacher import (
    _is_english_writing,
    _split_math_steps,
    _split_teacher_essay_lines,
    _teacher,
    _teacher_text,
)
