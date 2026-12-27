"""Canvas for subject diagrams."""
from __future__ import annotations

import math
from PIL import Image, ImageDraw, ImageFont
from backend.figures.numbers import _range
from pathlib import Path
from typing import Callable, NamedTuple


class Drawing(NamedTuple):
    canvas: Image.Image
    draw: ImageDraw.ImageDraw
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont
    small_font: ImageFont.ImageFont | ImageFont.FreeTypeFont
    title_font: ImageFont.ImageFont | ImageFont.FreeTypeFont
    vertex_font: ImageFont.ImageFont | ImageFont.FreeTypeFont
    measure_font: ImageFont.ImageFont | ImageFont.FreeTypeFont
    label: Callable
    place_free: Callable
    line: Callable
    transform: Callable
    arrow: Callable


def make_drawing() -> Drawing:
    canvas = Image.new("L", (1500, 900), 255)
    draw = ImageDraw.Draw(canvas)
    cjk_font = next(
        (p for p in (Path("C:/Windows/Fonts/simsun.ttc"), Path("C:/Windows/Fonts/msyh.ttc"), Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), Path("/System/Library/Fonts/PingFang.ttc")) if p.is_file()),
        None,
    )
    font = ImageFont.truetype(str(cjk_font), 44) if cjk_font is not None else ImageFont.load_default(size=42)
    small_font = ImageFont.truetype(str(cjk_font), 38) if cjk_font is not None else ImageFont.load_default(size=36)
    title_font = ImageFont.truetype(str(cjk_font), 50) if cjk_font is not None else ImageFont.load_default(size=48)

    latin_font = Path("C:/Windows/Fonts/arialbd.ttf")
    vertex_font = ImageFont.truetype(str(latin_font), 58) if latin_font.is_file() else ImageFont.load_default(size=54)
    measure_font = ImageFont.truetype(str(cjk_font), 46) if cjk_font is not None else ImageFont.load_default(size=44)

    def label(point, value, anchor="mm", face=None, *, halo=False):
        text = str(value)[:28]
        use_font = face or font
        if halo:
            left, top, right, bottom = draw.textbbox(point, text, font=use_font, anchor=anchor)
            draw.rectangle((left - 4, top - 3, right + 4, bottom + 3), fill=255)
        draw.text(point, text, font=use_font, fill=0, anchor=anchor)

    def place_free(candidates, value, *, face=None, pad=5, min_bg=200, halo=False, fallback=False):
        text = str(value)[:28]
        use_font = face or font
        for point, anchor in candidates:
            left, top, right, bottom = draw.textbbox(point, text, font=use_font, anchor=anchor)
            bounds = (int(left) - pad, int(top) - pad, math.ceil(right) + pad, math.ceil(bottom) + pad)
            if bounds[0] >= 0 and bounds[1] >= 0 and bounds[2] <= canvas.width and bounds[3] <= canvas.height:
                if canvas.crop(bounds).getextrema()[0] >= min_bg:
                    label(point, text, anchor=anchor, face=use_font, halo=halo)
                    return True
        if fallback and candidates:
            point, anchor = candidates[0]
            label(point, text, anchor=anchor, face=use_font, halo=True)
            return True
        return False

    def line(points, width=4):
        draw.line(points, fill=0, width=width, joint="curve")

    def transform(x_range, y_range, *, equal=False):
        xmin, xmax = _range(x_range)
        ymin, ymax = _range(y_range)
        xs, ys = 1240 / (xmax - xmin), 690 / (ymax - ymin)
        if equal:
            xs = ys = min(xs, ys)
        return lambda x, y: (750 + (x - (xmin + xmax) / 2) * xs, 445 - (y - (ymin + ymax) / 2) * ys)

    def arrow(start, end, *, vertical=False):
        line((start, end))
        x, y = end
        tip = [(x, y), (x - 12, y + 22), (x + 12, y + 22)] if vertical else [(x, y), (x - 22, y - 12), (x - 22, y + 12)]
        draw.polygon(tip, fill=0)

    return Drawing(
        canvas, draw, font, small_font, title_font, vertex_font, measure_font,
        label, place_free, line, transform, arrow,
    )
