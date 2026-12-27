"""Render declarative classroom diagrams as black-and-white, 300 dpi PNG."""
from __future__ import annotations

from backend.figures.axes import draw_axes
from backend.figures.canvas import Drawing, make_drawing
from backend.figures.conics import draw_conics
from backend.figures.construction import (
    _VERTEX_NAME_RE,
    _build_polygon_from_construct,
    _construct_geometry,
    _normalize_edge_groups,
    _parse_vertex_tokens,
    _solve_derived_point,
    _v_unit,
    right_triangle_from_text,
)
from backend.figures.functions import draw_functions
from backend.figures.geometry import draw_geometry
from backend.figures.normalize import (
    _DERIVED_KIND_ALIASES,
    _QUAD_KIND_ALIASES,
    _TRI_KIND_ALIASES,
    _normalize_derived_point,
    _normalize_diagram_spec,
)
from backend.figures.numbers import _coerce_angle_deg, _number, _range
from backend.figures.physics import _classify_force_role, draw_physics, resolve_incline_force_angle
from backend.figures.registry import RENDERERS, render
from backend.figures.scales import _nice_axis_ticks, _nice_scale
from backend.figures.solids import draw_solids
from backend.figures.statistics import draw_statistics
