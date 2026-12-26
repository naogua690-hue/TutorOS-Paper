"""Functions for subject diagrams."""
from __future__ import annotations

import math
from backend.figures.canvas import Drawing
from backend.figures.numbers import _number, _range
from backend.figures.scales import _nice_axis_ticks


def draw_functions(spec: dict, surface: Drawing) -> None:
    canvas = surface.canvas
    draw = surface.draw
    font = surface.font
    small_font = surface.small_font
    title_font = surface.title_font
    label = surface.label
    place_free = surface.place_free
    line = surface.line
    transform = surface.transform
    arrow = surface.arrow
    from backend.plot_expression import plot_function

    x_range, y_range = spec.get("x_range", [-5, 5]), spec.get("y_range", [-5, 5])
    xmin, xmax = _range(x_range)
    ymin, ymax = _range(y_range)
    xy = transform(x_range, y_range, equal=bool(spec.get("equal_aspect", True)))
    for field in ("expressions", "pieces"):
        if spec.get(field) and (not isinstance(spec[field], list) or len(spec[field]) > 12):
            raise ValueError("每幅函数图最多支持 12 条曲线或分段。")
    # Build normalized list of curve specs (backward compatible with single `expression`)
    curves = []
    if spec.get("pieces"):
        for idx, piece in enumerate(spec["pieces"]):
            if isinstance(piece, dict) and piece.get("expression"):
                pr = piece.get("range") or [xmin, xmax]
                curves.append({
                    "expression": piece["expression"],
                    "x_min": max(xmin, _number(pr[0])),
                    "x_max": min(xmax, _number(pr[1])),
                    "dashed": str(piece.get("style", "")).lower() == "dashed",
                    "label": piece.get("label") or (spec.get("equation_label") if idx == 0 else None),
                })
    elif spec.get("expressions"):
        for idx, item in enumerate(spec["expressions"]):
            if isinstance(item, str):
                curves.append({"expression": item, "x_min": xmin, "x_max": xmax, "dashed": False, "label": None})
            elif isinstance(item, dict) and item.get("expression"):
                curves.append({
                    "expression": item["expression"],
                    "x_min": max(xmin, _number(item["x_range"][0])) if item.get("x_range") else xmin,
                    "x_max": min(xmax, _number(item["x_range"][1])) if item.get("x_range") else xmax,
                    "dashed": str(item.get("style", "")).lower() == "dashed",
                    "label": item.get("label"),
                })
    elif spec.get("expression"):
        curves.append({
            "expression": spec["expression"],
            "x_min": xmin,
            "x_max": xmax,
            "dashed": False,
            "label": spec.get("equation_label") or spec.get("label") or (f"y = {spec['expression']}" if spec.get("show_equation") else None),
        })
    else:
        raise ValueError("函数图须提供 expression、expressions 或 pieces。")

    if not curves:
        raise ValueError("请至少提供一条有效曲线。")
    parsed_curves = []
    all_poly_deg1 = True
    for c_spec in curves:
        fn, degree = plot_function(c_spec["expression"])
        if degree not in (0, 1):
            all_poly_deg1 = False
        parsed_curves.append((c_spec, degree, fn))

    y_axis, x_axis = min(max(0, xmin), xmax), min(max(0, ymin), ymax)
    x_ticks, x_step = _nice_axis_ticks(xmin, xmax, target_ticks=8)
    y_ticks, y_step = _nice_axis_ticks(ymin, ymax, target_ticks=8)
    hide_ticks = bool(spec.get("hide_ticks", False))
    show_grid = False if hide_ticks else bool(spec.get("grid", all_poly_deg1 and len(parsed_curves) == 1))
    if show_grid:
        for tx in x_ticks:
            draw.line((xy(tx, ymin), xy(tx, ymax)), fill=228, width=2)
        for ty in y_ticks:
            draw.line((xy(xmin, ty), xy(xmax, ty)), fill=228, width=2)
    arrow(xy(xmin, x_axis), xy(xmax, x_axis))
    arrow(xy(y_axis, ymin), xy(y_axis, ymax), vertical=True)
    x_name = str(spec.get("x_label") or "x").strip() or "x"
    y_name = str(spec.get("y_label") or "y").strip() or "y"
    label((min(canvas.width - 16, xy(xmax, x_axis)[0] + 24), xy(xmax, x_axis)[1]), x_name, anchor="lm", halo=show_grid)
    label((xy(y_axis, ymax)[0], max(28, xy(y_axis, ymax)[1] - 34)), y_name, anchor="mm", halo=show_grid)
    if spec.get("title"):
        label((750, 34), spec["title"], face=title_font, halo=show_grid)

    # Optional dashed asymptotes (vertical x=c or horizontal y=c)
    for asym in spec.get("asymptotes", []):
        if isinstance(asym, dict):
            if "x" in asym:
                ax_v = _number(asym["x"])
                if xmin <= ax_v <= xmax:
                    p_top, p_bot = xy(ax_v, ymax), xy(ax_v, ymin)
                    for y_cur in range(int(p_top[1]), int(p_bot[1]), 22):
                        draw.line(((p_top[0], y_cur), (p_top[0], min(p_bot[1], y_cur + 12))), fill=80, width=3)
            if "y" in asym:
                ay_v = _number(asym["y"])
                if ymin <= ay_v <= ymax:
                    p_l, p_r = xy(xmin, ay_v), xy(xmax, ay_v)
                    for x_cur in range(int(p_l[0]), int(p_r[0]), 22):
                        draw.line(((x_cur, p_l[1]), (min(p_r[0], x_cur + 12), p_l[1])), fill=80, width=3)

    ticks = []
    if not hide_ticks:
        for tick in x_ticks:
            if abs(tick) < 1e-12 or tick > xmax - x_step * 0.15:
                continue
            px, py = xy(tick, x_axis)
            line(((px, py - 6), (px, py + 6)), 3)
            positions = [((px, py + 28), "mm"), ((px, py - 28), "mm")]
            ticks.append((f"{tick:g}", positions))
        for tick in y_ticks:
            if abs(tick) < 1e-12 or tick > ymax - y_step * 0.15:
                continue
            px, py = xy(y_axis, tick)
            line(((px - 6, py), (px + 6, py)), 3)
            positions = [
                ((px - 15, py), "rm"), ((px + 15, py), "lm"), ((px - 15, py + 22), "rm"),
                ((px - 15, py - 22), "rm"), ((px + 15, py + 22), "lm"), ((px + 15, py - 22), "lm")]
            ticks.append((f"{tick:g}", positions))
    if xmin < 0 < xmax and ymin < 0 < ymax:
        px, py = xy(0, 0)
        origin_label = "O" if hide_ticks else "0"
        ticks.append((origin_label, [((px - 15, py + 28), "rm"), ((px + 15, py + 28), "lm"),
                            ((px - 15, py - 28), "rm"), ((px + 15, py - 28), "lm")]))

    y_jump_limit = (ymax - ymin) * 0.45
    for c_idx, (c_spec, _, fn) in enumerate(parsed_curves):
        c_xmin, c_xmax = c_spec["x_min"], c_spec["x_max"]
        if c_xmax <= c_xmin:
            continue
        previous = None
        prev_y = None
        plotted = []
        steps = 600
        for i in range(steps + 1):
            x = c_xmin + (c_xmax - c_xmin) * i / steps
            try:
                y_raw = fn(x)
                if isinstance(y_raw, complex) or not math.isfinite(float(y_raw)):
                    raise ValueError("non-real")
                y = float(y_raw)
            except (ValueError, ZeroDivisionError, OverflowError, TypeError):
                previous = None
                prev_y = None
                continue
            if not ymin <= y <= ymax or (prev_y is not None and abs(y - prev_y) > y_jump_limit):
                previous = None
                prev_y = y if ymin <= y <= ymax else None
                continue
            point = xy(x, y)
            plotted.append(point)
            if previous and (not c_spec["dashed"] or i % 6 < 4):
                line((previous, point), 6 if not c_spec["dashed"] else 4)
            previous = point
            prev_y = y
        eq_text = c_spec.get("label")
        if eq_text and plotted:
            anchor_pt = plotted[min(len(plotted) - 1, int(len(plotted) * 0.72))]
            px, py = anchor_pt
            place_free(
                [((px + 20, py - 34), "lm"), ((px - 20, py - 34), "rm"),
                 ((px + 20, py + 34), "lm"), ((px - 20, py + 34), "rm"),
                 ((1350, 140), "rm"), ((180, 140), "lm")],
                eq_text, face=font, halo=True, fallback=True,
            )

    marked_points = []
    for item in spec.get("points", []):
        if isinstance(item, dict) and "x" in item and "y" in item:
            mx, my = _number(item["x"]), _number(item["y"])
            if xmin <= mx <= xmax and ymin <= my <= ymax:
                marked_points.append((mx, my, str(item.get("label") or f"({mx:g},{my:g})")))
    if spec.get("mark_intercepts") and len(parsed_curves) == 1 and parsed_curves[0][1] == 1:
        linear = parsed_curves[0][2]
        b = linear(0.)
        k = linear(1.) - b
        if ymin <= b <= ymax and xmin <= 0 <= xmax:
            marked_points.append((0.0, b, f"(0,{b:g})"))
        if abs(k) > 1e-12:
            x0 = -b / k
            if xmin <= x0 <= xmax and ymin <= 0 <= ymax and (abs(x0) > 1e-9 or abs(b) > 1e-9):
                marked_points.append((x0, 0.0, f"({x0:g},0)"))
    for mx, my, text in marked_points:
        px, py = xy(mx, my)
        draw.ellipse((px - 8, py - 8, px + 8, py + 8), fill=0)
        place_free(
            [((px + 14, py - 24), "lm"), ((px - 14, py - 24), "rm"),
             ((px + 14, py + 24), "lm"), ((px - 14, py + 24), "rm")],
            text, face=small_font, halo=True, fallback=True,
        )
    for value, positions in ticks:
        place_free(positions, value, face=font, halo=show_grid)
