"""Per-version PaperDocument 1.0 issue checker and export preflight planner."""
from __future__ import annotations

from backend.domain.choices import _MULTI_KEY_SEP_RE, _is_valid_multi_choice_answer
from backend.domain.scores import _num, effective_question_score
from backend.exporters.preflight import _UNREADY_P0_CODE_MAP, collect_unready_p0_items, plan_export
from backend.quality.checks import check_paper
from backend.quality.duplicates import (
    NEAR_DUP_THRESHOLD,
    _basic_dup_section_key,
    _normalize_stem_for_dup,
    _question_dup_signature,
    _section_has_shared_passage,
    stem_similarity,
)
from backend.quality.language import (
    _is_passage_blank_placeholder_stem,
    extract_group_word_bank,
    has_missing_english_essay_scaffold,
)
from backend.quality.math_syntax import check_math_syntax
from backend.quality.patterns import (
    _BARE_NUMBERED_LINE_RE,
    _BRACKET_PINYIN_RE,
    _CJK_RUN_RE,
    _DICTATION_HINT_RE,
    _ENGLISH_SCAFFOLD_LINE_RE,
    _EQ_HINT_RE,
    _ESSAY_GIVEN_SCAFFOLD_CLAIM_RE,
    _FORBIDDEN_TEX_MACROS,
    _GENERIC_STOP_ANSWERS,
    _INLINE_BLANK_TOKEN_RE,
    _KNOWN_TEX_COMMANDS,
    _LEADING_CN_SEC_RE,
    _LEADING_QNO_RE,
    _LEAK_IN_STEM_RE,
    _NUMBERED_PART_SEC_RE,
    _OBJECTIVE_QTYPES,
    _OBJECTIVE_SEC_TYPES,
    _PASSAGE_SLOT_AUX_SEC_TYPES,
    _PASSAGE_SLOT_SEC_TYPES,
    _PASSAGE_SLOT_STEM_RE,
    _PINYIN_SAME_STEM_RE,
    _STEM_DUP_STRIP_RE,
    _SYNONYM_BASIC_SECTION_TITLES,
    _TRAILING_EMPTY_PARENS_RE,
    _WORD_BANK_HEADER_RE,
)
from backend.quality.scoring import (
    _ALT_CAP_HINT_RE,
    _AWARD_CLAUSE_RE,
    _CAP_AWARD_RE,
    _DEDUCT_SCORE_RE,
    _EXPLICIT_TOTAL_RE,
    _INLINE_PAREN_SUBTOTAL_RE,
    _INLINE_SUBPART_HEAD_RE,
    _NESTED_SUBPART_HEAD_RE,
    _PAREN_SCORE_RE,
    _RUBRIC_ITEM_SCORE_RE,
    _SCORE_UNIT_EXCLUDE_FOLLOW,
    _STEM_SCORING_PROBLEM_RE,
    _UNIT_SCORE_RE,
    _check_scoring_text_consistency,
    _extract_step_scores,
    _is_scoring_check_eligible,
    _mask_spans,
)
from backend.quality.structure import (
    _cjk_len,
    _norm_leak_text,
    find_inline_blank_residuals,
    normalize_section_title,
)
