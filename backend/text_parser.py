"""Deterministic offline Paste Protocol v1 parser producing PaperDocument 1.0 candidates."""
from __future__ import annotations

from backend.parsing.context import has_upcoming_answer_line, has_upcoming_subpart
from backend.parsing.delimiters import _split_answers, split_outside_math, strip_rubric_prefix
from backend.parsing.finalize import finish_question
from backend.parsing.grammar import (
    KNOWN_SECTION_TYPES,
    _ANSWER_RE,
    _COLLAPSED_ANS_ITEM_RE,
    _DIRECTION_RE,
    _EXPLANATION_RE,
    _FENCE_RE,
    _GROUP_END_RE,
    _IMAGE_RE,
    _INLINE_SCORE_PREFIX_RE,
    _INLINE_SCORE_SUFFIX_RE,
    _NON_CONTINUATION_LINE_RE,
    _OPTION_RE,
    _PAPER_END_RE,
    _PASSAGE_END_RE,
    _PASSAGE_INLINE_END_RE,
    _PASSAGE_START_RE,
    _POINTS_RE,
    _QUESTION_RE,
    _RUBRIC_LEADING_PREFIX_RE,
    _RUBRIC_RE,
    _SECTION_RE,
    _SECTION_SCORE_RE,
    _SECTION_TYPE_ALIASES,
    _SUBPART_RE,
    _TITLE_RE,
    _WORD_BANK_LINE_RE,
)
from backend.parsing.parser import parse_paste_text
from backend.parsing.questions import (
    _EMBEDDED_OPT_LINE_RE,
    _INLINE_OPT_SEQ_RE,
    _INLINE_SUBPART_SPLIT_RE,
    _NON_SUBPART_SECTION_TYPES,
    _NUM_SUBPART_START_RE,
    _OPT_NORM_PREFIX_RE,
    _extract_inline_score,
    _extract_stem_embedded_opts,
    _norm_opt_cmp,
    _remap_q_choice_refs,
    _split_inline_subparts,
    parse_collapsed_answers,
)
from backend.parsing.result import build_result
from backend.parsing.sections import _default_qtype, _normalize_section_type, extract_word_bank_items
from backend.parsing.source import _line_spans
