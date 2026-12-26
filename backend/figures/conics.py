"""Conics for subject diagrams."""
from __future__ import annotations

import math
from backend.figures.canvas import Drawing
from backend.figures.numbers import _number


def draw_conics(spec: dict, surface: Drawing) -> None:
    draw = surface.draw
    small_font = surface.small_font
    title_font = surface.title_font
    label = surface.label
    place_free = surface.place_free
    line = surface.line
    transform = surface.transform
    arrow = surface.arrow
    ctype = str(spec.get("conic_type") or spec.get("type") or "ellipse").strip().lower()
    cx, cy = map(_number, spec.get("center", [0, 0]))
    axis = str(spec.get("axis", "x")).strip().lower()
    if ctype == "ellipse":
        a = _number(spec.get("a", 5))
        b = _number(spec.get("b", 3))
        if a <= 0 or b <= 0:
            raise ValueError("椭圆半轴须为正。")
        rx, ry = (a, b) if axis == "x" else (b, a)
        span = max(rx, ry) * 1.35
        xy = transform([cx - span, cx + span], [cy - span, cy + span], equal=True)
        arrow(xy(cx - span, 0), xy(cx + span, 0))
        arrow(xy(0, cy - span), xy(0, cy + span), vertical=True)
        pts = [xy(cx + rx * math.cos(t), cy + ry * math.sin(t)) for t in [i * 2 * math.pi / 240 for i in range(241)]]
        line(pts, 6)
        c_val = math.sqrt(abs(a * a - b * b))
        if c_val > 1e-6 and spec.get("show_foci", True):
            f_pts = [(cx - c_val, cy), (cx + c_val, cy)] if axis == "x" else [(cx, cy - c_val), (cx, cy + c_val)]
            for idx, (fx, fy) in enumerate(f_pts, 1):
                px, py = xy(fx, fy)
                draw.ellipse((px - 7, py - 7, px + 7, py + 7), fill=0)
                place_free([((px, py + 28), "mm"), ((px, py - 28), "mm")], f"F{idx}", face=small_font, halo=True, fallback=True)
    elif ctype == "hyperbola":
        a = _number(spec.get("a", 3))
        b = _number(spec.get("b", 4))
        if a <= 0 or b <= 0:
            raise ValueError("双曲线参数须为正。")
        span = max(a, b) * 2.2
        xy = transform([cx - span, cx + span], [cy - span, cy + span], equal=True)
        arrow(xy(cx - span, 0), xy(cx + span, 0))
        arrow(xy(0, cy - span), xy(0, cy + span), vertical=True)
        slope = (b / a) if axis == "x" else (a / b)
        for sgn in (1, -1):
            p1, p2 = xy(cx - span * 0.9, cy - sgn * slope * span * 0.9), xy(cx + span * 0.9, cy + sgn * slope * span * 0.9)
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            tot = math.hypot(dx, dy)
            for step_i in range(0, int(tot), 24):
                s = (p1[0] + dx * step_i / tot, p1[1] + dy * step_i / tot)
                e = (p1[0] + dx * min(tot, step_i + 14) / tot, p1[1] + dy * min(tot, step_i + 14) / tot)
                draw.line((s, e), fill=90, width=3)
        for branch in (-1, 1):
            pts = []
            for i in range(-80, 81):
                t = i * 0.02
                if axis == "x":
                    x_v, y_v = cx + branch * a * math.cosh(t), cy + b * math.sinh(t)
                else:
                    x_v, y_v = cx + b * math.sinh(t), cy + branch * a * math.cosh(t)
                if abs(x_v - cx) <= span and abs(y_v - cy) <= span:
                    pts.append(xy(x_v, y_v))
            if len(pts) >= 2:
                line(pts, 6)
        c_val = math.hypot(a, b)
        if spec.get("show_foci", True):
            f_pts = [(cx - c_val, cy), (cx + c_val, cy)] if axis == "x" else [(cx, cy - c_val), (cx, cy + c_val)]
            for idx, (fx, fy) in enumerate(f_pts, 1):
                px, py = xy(fx, fy)
                draw.ellipse((px - 7, py - 7, px + 7, py + 7), fill=0)
                place_free([((px, py + 28), "mm"), ((px, py - 28), "mm")], f"F{idx}", face=small_font, halo=True, fallback=True)
    elif ctype == "parabola":
        p_val = _number(spec.get("p", 2))
        if abs(p_val) < 1e-6:
            raise ValueError("抛物线焦准距 p 不能为零。")
        span = abs(p_val) * 3.2
        xy = transform([cx - span, cx + span], [cy - span, cy + span], equal=True)
        arrow(xy(cx - span, 0), xy(cx + span, 0))
        arrow(xy(0, cy - span), xy(0, cy + span), vertical=True)
        pts = []
        for i in range(-120, 121):
            t = (i / 120.0) * span * 0.85
            if axis == "x":
                x_v, y_v = cx + (t * t) / (2 * p_val), cy + t
            else:
                x_v, y_v = cx + t, cy + (t * t) / (2 * p_val)
            if abs(x_v - cx) <= span and abs(y_v - cy) <= span:
                pts.append(xy(x_v, y_v))
        if len(pts) >= 2:
            line(pts, 6)
        fx, fy = (cx + p_val / 2, cy) if axis == "x" else (cx, cy + p_val / 2)
        px, py = xy(fx, fy)
        draw.ellipse((px - 7, py - 7, px + 7, py + 7), fill=0)
        place_free([((px + 18, py - 22), "lm"), ((px - 18, py - 22), "rm")], "F", face=small_font, halo=True, fallback=True)
    else:
        raise ValueError(f"不支持的圆锥曲线类型：{ctype}")
    if spec.get("title"):
        label((750, 34), spec["title"], face=title_font)
