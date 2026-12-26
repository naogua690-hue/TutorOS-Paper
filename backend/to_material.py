"""Pure adapter projecting PaperDocument 1.0 snapshots into print_document material dicts.

Never mutates or writes back legacy structures. Enforces strict student-edition whitelist projection.
"""
from __future__ import annotations

from backend.domain.media import _filter_media_images_for_audience
from backend.exporters.projection.formatting import (
    _MATH_BRANCH_SUBJECTS,
    _SUBJECT_NAMES,
    _best_answer_len,
    _blank_widths_for_question,
    _is_sentence_blank,
    _normalize_section_type_for_print,
    _num,
    _section_uniform_blank_width,
    _table_to_markdown,
)
from backend.exporters.projection.material import to_material
from backend.exporters.projection.passages import _PASSAGE_WB_PREFIX_RE, _build_group_passage
from backend.exporters.projection.question import _project_question
from backend.exporters.projection.rubric import (
    _EXPLICIT_RUBRIC_SCORE_RE,
    _PAREN_SUBTOTAL_RE,
    _RUBRIC_AMBIG_RE,
    _SUBPART_HEAD_SCORE_RE,
    _SUBTOTAL_CLAUSE_RE,
    _SUBTOTAL_INLINE_RE,
    _parse_explicit_rubric_points,
    _strip_subtotals,
    extract_explicit_line_score,
)
