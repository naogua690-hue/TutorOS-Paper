"""Normalize the small model response into the same editable text as external AI."""
from __future__ import annotations

from backend.generation.assembly import assemble
from backend.generation.fields import field
from backend.generation.illustrations import (
    _STATS_DATA_LINE_RE,
    _STATS_FIG_REF_RE,
    _clean_diagram_alt,
    _synthesize_stats_diagram_from_passage,
    _try_render_diagram,
)
from backend.generation.json_repair import (
    _is_valid_json_string_close,
    _loads_json_tolerant,
    _repair_json_text,
    _skip_ws,
    _strip_json_fences_and_bounds,
)
from backend.generation.lint import (
    _ANCHOR_FINGERPRINTS,
    _EN_TENSE_NAME_RE,
    _HINT_LEAK_RE,
    _TENSE_NAME_RE,
    _WRITING_BE_ING_LEAK_RE,
    equation_warning,
    lint_student_question,
    repeated_boundary,
)
from backend.generation.normalize import (
    _CLASSICAL_BREAK_PUNCT_RE,
    _CLASSICAL_NOTE_RE,
    _INLINE_BLANK_TOKEN_RE,
    _TITLE_TYPE_ONLY_DENYLIST,
    _auto_blank_cloze_passage,
    _estimate_unpack_minutes,
    _extract_cloze_answer_text,
    _fmt_points,
    _infer_subjective_question_points,
    _parse_rubric_items,
    _sanitize_paper_title,
    _strip_classical_break_punctuation,
    _strip_passage_wrappers,
    _unambiguous_rubric_sum,
)
from backend.generation.options import (
    _EMBEDDED_OPT_LINE_RE,
    _INLINE_OPT_SEQ_RE,
    _OPTION_PREFIX_RE,
    _SUBPART_LINE_START_RE,
    _extract_embedded_options,
    _format_stem_preserving_subparts,
    _norm_opt_text,
    _reconcile_question_options,
    _remap_choice_answer_and_expl,
    _strip_opt_prefix,
    prepare_paper_choices,
)
from backend.generation.prompts import SYSTEM, SYSTEM_BASE_V2, _SECTION_TYPE_LABELS
from backend.generation.requirements import (
    _CN_NUM,
    _INLINE_SUB_COUNT_RE,
    _ITEM_COUNT_WITH_UNIT_RE,
    _NON_QUESTION_NOUN_PREFIX_RE,
    _PAREN_SUB_COUNT_RE,
    _TOTAL_COUNT_RE,
    _extract_clause_question_count,
    _norm_compare,
    _parse_cn_or_digit,
    _split_top_level_clauses,
    detect_requested_count,
    extract_teacher_requirement,
)


def unpack(raw, limits=None, *, raw_requirement="", save_asset=None):
    return assemble(
        raw, limits, raw_requirement=raw_requirement, save_asset=save_asset,
        render_diagram=_try_render_diagram,
    )
