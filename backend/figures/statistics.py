"""Statistics for subject diagrams."""
from __future__ import annotations

import math
from backend.figures.canvas import Drawing
from backend.figures.numbers import _number
from backend.figures.scales import _nice_scale


def draw_statistics(spec: dict, surface: Drawing) -> None:
    draw = surface.draw
    font = surface.font
    small_font = surface.small_font
    title_font = surface.title_font
    label = surface.label
    place_free = surface.place_free
    line = surface.line
    arrow = surface.arrow
    kind = spec["kind"]
    values = [_number(value) for value in spec["values"]]
    labels = spec.get("labels", list(range(1, len(values) + 1)))
    if kind == "line":
        if not 1 <= len(values) <= 12 or len(labels) != len(values) or not all(math.isfinite(v) for v in values):
            raise ValueError("折线图需要 1–12 个有效数据，且标签数量一致。")
    elif not 1 <= len(values) <= 12 or len(labels) != len(values) or min(values) < 0 or not max(values):
        raise ValueError("统计图需要 1–12 个非负数据，且至少一个为正。")
    if kind == "pie":
        if spec.get("title"):
            label((750, 44), spec["title"], face=title_font)
        angle, total = -90, sum(values)
        for value, name in zip(values, labels):
            if value == 0:
                continue
            sweep = 360 * value / total
            draw.pieslice((460, 150, 1040, 730), angle, angle+sweep, outline=0, width=5)
            mid = math.radians(angle + sweep / 2)
            c, s = math.cos(mid), math.sin(mid)
            place_free(
                [
                    ((750 + 385 * c, 440 + 330 * s), "mm"),
                    ((750 + 430 * c, 440 + 365 * s), "mm"),
                    ((750 + 350 * c, 440 + 295 * s), "mm"),
                ],
                f"{name} ({value:g})",
                halo=True,
                fallback=True,
            )
            angle += sweep
    else:
        left_x, right_x, top_y, bottom_y = 175, 1390, 190, 740
        peak = max(values)
        trough = min(values)
        has_negative = kind == "line" and trough < 0
        if has_negative:
            span = max(peak - trough, 1.0)
            raw_max = max(peak + span * 0.16, 0.0)
            raw_min = min(trough - span * 0.16, 0.0)
            if spec.get("y_max") is not None:
                raw_max = _number(spec["y_max"])
                if raw_max < peak:
                    raise ValueError("纵轴上限不能小于数据最大值。")
            if spec.get("y_min") is not None:
                raw_min = _number(spec["y_min"])
                if raw_min > trough:
                    raise ValueError("纵轴下限不能大于数据最小值。")
            raw_span = max(raw_max - raw_min, 1e-6)
            exp = math.floor(math.log10(raw_span / 5.0))
            base = 10.0 ** exp
            tick_step = next(m * base for m in (1.0, 2.0, 2.5, 5.0, 10.0) if raw_span / (m * base) <= 6.5)
            y_min = math.floor(raw_min / tick_step) * tick_step if spec.get("y_min") is None else raw_min
            y_max = math.ceil(raw_max / tick_step) * tick_step if spec.get("y_max") is None else raw_max
            y_span = max(y_max - y_min, 1e-6)
            if spec.get("title"):
                label((750, 38), spec["title"], face=title_font)
            y_label = str(spec.get("y_label") or "").strip()
            unit = str(spec.get("unit") or "").strip()
            y_caption = f"{y_label}（{unit}）" if y_label and unit else (y_label or (f"单位：{unit}" if unit else ""))
            if y_caption:
                label((left_x + 26, top_y - 68), y_caption, anchor="lm", face=font)
            tv = math.ceil(y_min / tick_step) * tick_step
            while tv <= y_max + tick_step * 1e-6:
                tv_clean = 0.0 if abs(tv) < tick_step * 1e-9 else round(tv, 8)
                ty = bottom_y - (bottom_y - top_y) * ((tv_clean - y_min) / y_span)
                draw.line(((left_x, ty), (right_x - 20, ty)), fill=220, width=2)
                line(((left_x - 10, ty), (left_x, ty)), 3)
                label((left_x - 18, ty), f"{tv_clean:g}", anchor="rm", face=small_font)
                tv += tick_step
            zero_y = bottom_y - (bottom_y - top_y) * ((0.0 - y_min) / y_span) if y_min <= 0 <= y_max else bottom_y
            arrow((left_x, zero_y), (right_x, zero_y))
            arrow((left_x, bottom_y), (left_x, top_y - 54), vertical=True)
            x_label = str(spec.get("x_label") or "").strip()
            if x_label:
                label((right_x + 8, zero_y + 34), x_label, anchor="rm", face=small_font)
            points = []
            step = (right_x - left_x - 50) / len(values)
            dense_x = len(values) >= 7 or any(len(str(name)) > 5 for name in labels)
            x_font = small_font if dense_x else font
            prev_right = -1e9
            stagger = False
            for index, (value, name) in enumerate(zip(values, labels)):
                x = left_x + 25 + step * (index + 0.5)
                y = bottom_y - (bottom_y - top_y) * ((value - y_min) / y_span)
                line(((x, zero_y), (x, zero_y + 8)), 3)
                name_text = str(name)[:14]
                bx0, _, bx1, _ = draw.textbbox((x, bottom_y + 38), name_text, font=x_font, anchor="mm")
                if bx0 <= prev_right + 8:
                    stagger = not stagger
                else:
                    stagger = False
                prev_right = bx1
                label((x, bottom_y + (72 if stagger else 38)), name_text, face=x_font)
                points.append((x, y))
            line(points, 5)
            for x, y in points:
                draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=0)
        else:
            if spec.get("y_max") is not None:
                y_max = _number(spec["y_max"])
                if y_max < peak:
                    raise ValueError("纵轴上限不能小于数据最大值。")
                tick_count = 4
                tick_step = y_max / tick_count
            else:
                # Reserve 15%-20%+ headroom above the tallest bar so value labels never fall inside the bar.
                y_max, tick_count, tick_step = _nice_scale(peak * 1.18, ticks=4)
            if spec.get("title"):
                label((750, 38), spec["title"], face=title_font)
            y_label = str(spec.get("y_label") or "").strip()
            unit = str(spec.get("unit") or "").strip()
            y_caption = f"{y_label}（{unit}）" if y_label and unit else (y_label or (f"单位：{unit}" if unit else ""))
            if y_caption:
                label((left_x + 26, top_y - 68), y_caption, anchor="lm", face=font)
            for tick_idx in range(1, tick_count + 1):
                tv = tick_step * tick_idx
                ty = bottom_y - (bottom_y - top_y) * (tv / y_max)
                draw.line(((left_x, ty), (right_x - 20, ty)), fill=220, width=2)
                line(((left_x - 10, ty), (left_x, ty)), 3)
                label((left_x - 18, ty), f"{tv:g}", anchor="rm", face=small_font)
            label((left_x - 18, bottom_y), "0", anchor="rm", face=small_font)
            arrow((left_x, bottom_y), (right_x, bottom_y))
            arrow((left_x, bottom_y), (left_x, top_y - 54), vertical=True)
            x_label = str(spec.get("x_label") or "").strip()
            if x_label:
                label((right_x + 8, bottom_y + 42), x_label, anchor="rm", face=small_font)
            points = []
            step = (right_x - left_x - 50) / len(values)
            dense_x = len(values) >= 7 or any(len(str(name)) > 5 for name in labels)
            x_font = small_font if dense_x else font
            prev_right = -1e9
            stagger = False
            for index, (value, name) in enumerate(zip(values, labels)):
                x = left_x + 25 + step * (index + 0.5)
                y = bottom_y - (bottom_y - top_y) * (value / y_max)
                line(((x, bottom_y), (x, bottom_y + 8)), 3)
                name_text = str(name)[:14]
                bx0, _, bx1, _ = draw.textbbox((x, bottom_y + 38), name_text, font=x_font, anchor="mm")
                if bx0 <= prev_right + 8:
                    stagger = not stagger
                else:
                    stagger = False
                prev_right = bx1
                label((x, bottom_y + (72 if stagger else 38)), name_text, face=x_font)
                points.append((x, y))
                if kind == "bar":
                    half_w = min(step * 0.28, 64)
                    draw.rectangle((x - half_w, y, x + half_w, bottom_y), fill=225, outline=0, width=5)
            if kind == "line":
                line(points, 5)
                for x, y in points:
                    draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=0)
        value_font = small_font if dense_x else font
        if kind == "bar" and not dense_x:
            large = font.font_variant(size=66)
            if all(draw.textlength(f"{v:g}", font=large) + 24 < step for v in values):
                value_font = large
        for (x, y), value in zip(points, values):
            candidates = [((x, y - 28), "mm"), ((x, y - 50), "mm")]
            if value_font.size > font.size:
                candidates = [((x, y - 45), "mm"), ((x, y + 48), "mm")]
            if y < 96:
                candidates.append(((x, y + 32), "mm"))
            place_free(candidates, f"{value:g}", face=value_font, halo=True, fallback=True)
