"""Declarative diagram contract validation, sanitization, and local asset rendering."""
from __future__ import annotations

from backend.domain.audience import STUDENT_ONLY_IMG_PREFIX, TEACHER_ONLY_IMG_PREFIX
from backend.figures.contracts import (
    _ANGLE_90_RE,
    _COORD_LABEL_RE,
    _EQUAL_PAIR_RE,
    _GEOM_KINDS,
    _GEOM_POINT_PATTERNS,
    _INTERCEPT_ASK_RE,
    _PARALLEL_PAIR_RE,
    _PERP_PAIR_RE,
    _PROOF_SPLIT_RE,
    _REFERS_TO_FIGURE_RE,
    _SOLID_DEFAULT_VERTICES,
    _enforce_given_right_triangle,
    _extract_group_pairs,
    check_diagram_completeness,
    sanitize_diagram_contract,
    stem_asks_intercepts_without_figure,
    validate_diagram_contract,
)
from backend.figures.normalize import _normalize_diagram_spec
from backend.figures.images import inspect_diagram_image, verify_image_bytes
from backend.figures.variants import (
    _CONCRETE_DEGREE_RE,
    _infer_default_forces,
    _stem_uses_abstract_theta,
    build_split_diagram_specs,
)
from backend.subject_diagrams import render as render_subject_diagram


def render_diagram(spec: dict, *, alt: str = "题图", stem: str = "", answers=None, sanitize: bool = False) -> bytes:
    """Validate/sanitize a declarative diagram spec and render verified PNG bytes."""
    if not isinstance(spec, dict):
        raise ValueError("题图声明必须是 JSON 对象。")
    spec = _normalize_diagram_spec(spec)
    spec_to_use = sanitize_diagram_contract(spec, stem=stem, answers=answers) if sanitize else spec
    validate_diagram_contract(spec_to_use, alt, stem=stem, answers=answers)
    try:
        raw = render_subject_diagram(spec_to_use)
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, OSError) as exc:
        raise ValueError(f"题图绘制失败：{exc}") from exc
    inspect_diagram_image(raw)
    return raw


def passage_payload(first: dict | None) -> dict:
    if first and (first.get("passage_id") or first.get("passage_payload")):
        return first.get("passage_payload") or {}
    return {}
