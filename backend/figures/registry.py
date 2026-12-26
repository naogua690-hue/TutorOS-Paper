"""Registry for subject diagrams."""
from __future__ import annotations

from backend.figures import lessons
from backend.figures.axes import draw_axes
from backend.figures.canvas import make_drawing
from backend.figures.conics import draw_conics
from backend.figures.functions import draw_functions
from backend.figures.geometry import draw_geometry
from backend.figures.normalize import _normalize_diagram_spec
from backend.figures.physics import draw_physics
from backend.figures.solids import draw_solids
from backend.figures.statistics import draw_statistics
from io import BytesIO


RENDERERS = {
    "timeline": lessons.timeline,
    "meter": lessons.meter,
    "circuit": lessons.circuit,
    "ticket": lessons.ticket,
    "number_line": draw_axes,
    "function": draw_functions,
    "conic": draw_conics,
    "solid_geometry": draw_solids,
    "force_diagram": draw_physics,
    "bar": draw_statistics,
    "line": draw_statistics,
    "pie": draw_statistics,
    "triangle": draw_geometry,
    "circle": draw_geometry,
    "quadrilateral": draw_geometry,
}


def render(spec):
    if not isinstance(spec, dict):
        raise ValueError("请使用绘图 JSON 对象。")
    spec = _normalize_diagram_spec(spec)
    surface = make_drawing()
    try:
        renderer = RENDERERS.get(spec.get("kind"))
        if renderer is None:
            raise ValueError("请选择数轴、函数、柱/折/扇形图、三角形、圆或四边形。")
        renderer(spec, surface)
    except (KeyError, TypeError, IndexError, SyntaxError, OverflowError, ImportError) as exc:
        raise ValueError(f"绘图参数有误：{exc}") from exc

    output = BytesIO()
    surface.canvas.save(output, "PNG", dpi=(300, 300))
    return output.getvalue()
