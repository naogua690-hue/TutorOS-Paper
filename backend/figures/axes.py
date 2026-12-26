"""Axes for subject diagrams."""
from __future__ import annotations

from backend.figures.canvas import Drawing
from backend.figures.numbers import _number, _range
from backend.figures.scales import _nice_axis_ticks


def draw_axes(spec: dict, surface: Drawing) -> None:
    draw = surface.draw
    label = surface.label
    line = surface.line
    arrow = surface.arrow
    low, high = _range(spec.get("range", [-5, 5]))
    at = lambda x: 118 + (x - low) / (high - low) * 1244
    arrow((86, 480), (1410, 480))
    nl_ticks, _ = _nice_axis_ticks(low, high, target_ticks=10, include_bounds=True)
    for v in nl_ticks:
        x = at(v)
        line(((x, 467), (x, 493)))
        label((x, 551), f"{v:g}")
    a, b, a_open, b_open = spec["interval"]
    a, b = _number(a), _number(b)
    if not low <= a < b <= high or type(a_open) is not bool or type(b_open) is not bool:
        raise ValueError("有限区间须位于数轴范围内，并写明端点是否开放。")
    line(((at(a), 480), (at(a), 385), (at(b), 385), (at(b), 480)), 8)
    for value, opened in ((a, a_open), (b, b_open)):
        x = at(value)
        draw.ellipse((x-12, 468, x+12, 492), fill=255 if opened else 0, outline=0, width=4)
        label((x, 346), f"{value:g}")
