"""STEM Paper Verification Engine (M4):
- Layer 2: Deterministic hard gates (P0 / P1)
- Layer 1: Answer-stripped blind-solve preparation & comparison (MATCH / MISMATCH / UNSOLVABLE / NEEDS_HUMAN)
- Layer 3: High-risk human 2-minute spot-check list generator (Markdown + JSON)
"""
from __future__ import annotations

from backend.domain.questions import (
    _CHOICE_SECTION_TYPES,
    _LEADING_QNO_RE,
    _VALID_CHOICE_LETTERS,
    _is_choice_question,
    _iter_questions,
    _normalize_option_item,
    _num,
    _to_decimal,
)
from backend.quality.media import (
    _FIG_REF_RE,
    _HUMANITIES_GATE_SUBJECTS,
    _MD_TABLE_ROW_RE,
    _MD_TABLE_SEP_RE,
    _NO_DIAGRAM_NEGATION_RE,
    _NO_TABLE_NEGATION_RE,
    _TABLE_REF_RE,
    _has_bound_diagram,
    _has_bound_table,
    _media_has_table,
    _media_has_visual,
    _stem_requires_diagram,
    _stem_requires_table,
    _text_has_table_payload,
)
from backend.quality.subjects import (
    _DECLARED_TOTAL_RE,
    _EXPERIMENT_RE,
    _FORBIDDEN_ASCII_STOPWORDS,
    _GEOMETRY_RE,
    _PROOF_RE,
    _SUBJECTIVE_QTYPES,
    _UNSOLVABLE_HINT_RE,
    _collect_forbidden_topics,
    _expand_forbidden_terms,
    _extract_declared_total,
    _matches_term,
    _question_full_text,
    verify_deterministic_gates,
)
from backend.verification.blind import _ANSWER_KEYS_TO_STRIP, strip_answers_for_blind_solve
from backend.verification.comparison import (
    _extract_entry_script_verification,
    _index_blind_results,
    compare_blind_solve_results,
)
from backend.verification.equivalence import (
    _CN_ANSWER_LEAD_RE,
    _CN_QUANTITY_PREFIX_RE,
    _CN_QUANTITY_SUFFIX_RE,
    _COORD_PAIR_RE,
    _EXPLANATORY_PAREN_REMARK_RE,
    _EXPLANATORY_REJECT_RE,
    _FALSIFICATION_RE,
    _LATEX_SIZE_CMD_RE,
    _LATEX_TEXT_CMD_RE,
    _ONE_SIDED_DOMAIN_NOTE_RE,
    _POLARITY_CONFLICT_GROUPS,
    _PROOF_PLACEHOLDER_RE,
    _SCI_NOTATION_RE,
    _SCRIPT_STATUS_LEAD_RE,
    _SUBPART_ANS_SPLIT_RE,
    _TRAILING_UNIT_RE,
    _UNICODE_SUB_TRANS,
    _UNICODE_SUP_RUN_RE,
    _UNICODE_SUP_TRANS,
    _UNIT_SCALES_TO_BASE,
    _VAR_PREFIX_RE,
    _answers_match,
    _clean_latex_text,
    _extract_unit_and_value,
    _is_proof_placeholder_answer,
    _math_values_equivalent,
    _norm_unit,
    _normalize_plain_answer,
    _pair_answer_subparts,
    _parse_numeric_rational,
    _replace_unicode_sup,
    _single_part_match,
    _split_numbered_subpart_answers,
    _split_outside_parens,
    _strip_cn_answer_lead,
    _strip_cn_quantity_wrappers,
    _strip_equivalent_paren_note,
    _strip_explanatory_paren_remark,
    _strip_one_sided_domain_note,
    _strip_subpart_lead_markers,
    _strip_var_prefix,
    _unit_scaled_equivalent,
    _unordered_items_match,
)
from backend.verification.scripts import (
    _ALGEBRAIC_INEQ_RE,
    _NUM_TOKEN_RE,
    _QUALITATIVE_SCRIPT_STATUSES,
    _SCRIPT_FAIL_STATUSES,
    _SCRIPT_SIGNAL_KEYS,
    _SCRIPT_UNSOLVABLE_STATUSES,
    _coerce_computed_answer,
    _extract_numeric_tokens,
    _has_polarity_conflict,
    _is_human_only_question,
    _is_pure_math_or_formula_clause,
    _normalize_script_record,
    _reconcile_verified_script_summary,
    parse_script_output,
)
from backend.verification.spot_check import (
    _RAW_SCRIPT_KV_RE,
    _REASON_LABELS,
    _describe_script_block_reasons,
    _format_blind_spot_check_notes,
    _format_expected_answers_text,
    _split_and_clean_reason,
    generate_human_spot_check,
)
from typing import Any


def verify_stem_paper(
    paper_doc: dict[str, Any],
    *,
    blind_results: list[dict[str, Any]] | dict[Any, Any] | str | None = None,
    script_results: list[dict[str, Any]] | dict[Any, Any] | str | None = None,
    forbidden_topics: list[str] | None = None,
    declared_total_score: float | int | None = None,
    expected_question_numbers: list[int] | None = None,
) -> dict[str, Any]:
    """One-shot 3-layer STEM verification pipeline combining Layer 2, Layer 1, and Layer 3."""
    gate_report = verify_deterministic_gates(
        paper_doc,
        forbidden_topics=forbidden_topics,
        declared_total_score=declared_total_score,
        expected_question_numbers=expected_question_numbers,
    )
    blind_pack = strip_answers_for_blind_solve(paper_doc)
    blind_report = (
        compare_blind_solve_results(paper_doc, blind_results if blind_results is not None else [], script_results=script_results)
        if (blind_results is not None or script_results is not None)
        else None
    )
    spot_check = generate_human_spot_check(
        paper_doc,
        gate_report=gate_report,
        blind_report=blind_report,
    )
    return {
        "layer2_gates": gate_report,
        "layer1_blind_solve": {
            "stripped_question_count": len(blind_pack["questions"]),
            "comparison": blind_report,
        },
        "layer3_spot_check": spot_check,
    }
