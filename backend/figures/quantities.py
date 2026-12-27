"""Black and white quantity models. A small, validated recipe drives both SVG and PNG."""
from __future__ import annotations

import json
from io import BytesIO
from xml.etree import ElementTree as ET

from PIL import Image, PngImagePlugin

from backend.figures.canvas import make_drawing
from backend.figures.numbers import _number


def _label(value, limit):
    if not isinstance(value, str) or len(value) > limit or not value.isprintable():
        raise ValueError(f"标注须为不超过 {limit} 字的短文本。")
    return value


def _recipe(spec):
    values = spec.get("values")
    if spec.get("kind") == "segment" and spec.get("mode") == "multiple" and "factor" in spec:
        if spec.get("unknown") == "ratio" or values is not None:
            raise ValueError("倍数图不能同时指定两个数量和已知倍数。")
        base, factor = _number(spec.get("base")), _number(spec["factor"])
        if not factor.is_integer() or not 2 <= factor <= 7:
            raise ValueError("倍数应为 2–7 的整数。")
        values = [base, base * factor]
    if not isinstance(values, list) or not 2 <= len(values) <= 6:
        raise ValueError("数量示意图需要 2–6 个已知量。")
    values = [_number(v) for v in values]
    if min(values) <= 0:
        raise ValueError("数量应为正数。")
    labels = spec.get("labels", [""] * len(values))
    if not isinstance(labels, list) or len(labels) != len(values):
        raise ValueError("每个已知量均须对应一个标签。")
    clean = dict(kind=spec["kind"], labels=[_label(v, 6) for v in labels],
                 values=values, unit=_label(spec.get("unit", ""), 3))
    if clean["kind"] == "segment":
        mode = spec.get("mode")
        if mode not in {"sum", "difference", "multiple"} or len(values) != 2:
            raise ValueError("请明确两段总长、相差或倍数关系。")
        if min(values) / max(values) < 0.14 or any(len(f"{v:g}") > 7 for v in values):
            raise ValueError("线段比例或标值过密，请调整量纲。")
        if mode == "difference" and values[0] == values[1]:
            raise ValueError("等长线段无法标出差段。")
        if mode == "multiple":
            if spec.get("unknown") == "ratio":
                clean["unknown"] = "ratio"
            lo, hi = min(values), max(values)
            if hi <= lo or not (hi / lo).is_integer():
                raise ValueError("等份图需要整数倍关系。")
        clean["mode"] = mode
    elif clean["kind"] == "objects":
        if any(not v.is_integer() or v > 40 for v in values) or sum(values) > 96:
            raise ValueError("实物图每组限 1–40 个，最多 96 个。")
    else:
        raise ValueError("未知数量关系图。")
    return clean


class _Drawing:
    def __init__(self):
        self.surface = make_drawing()
        self.svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                              width="1500", height="540", viewBox="0 0 1500 540")

    def line(self, *points, width=5):
        self.surface.line(points, width)
        ET.SubElement(self.svg, "polyline", points=" ".join(f"{x},{y}" for x, y in points),
                      fill="none", stroke="black", attrib={"stroke-width": str(width)})

    def text(self, x, y, value):
        if not value:
            return
        self.surface.label((x, y), value, face=self.surface.title_font)
        ET.SubElement(self.svg, "text", x=str(x), y=str(y+17),
                      attrib={"font-size": "50", "font-family": "SimSun, Noto Serif CJK SC, serif",
                              "text-anchor": "middle"}).text = value

    def dot(self, x, y, r):
        self.surface.draw.ellipse((x-r, y-r, x+r, y+r), fill=0)
        ET.SubElement(self.svg, "circle", cx=str(x), cy=str(y), r=str(r))

    def span(self, x, end, y, label):
        self.line((x, y-22), (x, y+22))
        self.line((x, y), (end, y))
        self.line((end, y-22), (end, y+22))
        self.text((x+end)/2, y-61, label)


def _segments(d, spec):
    a, b = spec["values"]
    first, second = spec["labels"]
    unit = spec["unit"]
    mode = spec["mode"]
    if mode == "sum":
        split = 100 + 1300*a/(a+b)
        d.span(100, split, 220, f"{first} {a:g}{unit}")
        d.span(split, 1400, 220, f"{second} {b:g}{unit}")
        d.line((100, 268), (100, 310), (750, 342), (1400, 310), (1400, 268))
        d.text(750, 410, "？" + unit)
        return
    x = 354
    ends = [x + 1060*v/max(a,b) for v in (a,b)]
    ask_ratio = spec.get("unknown") == "ratio"
    hi_idx = 0 if a > b else 1
    lo_idx = 1 - hi_idx
    for i, (value, end, label) in enumerate(zip((a, b), ends, (first, second))):
        y = 142 + i*296
        d.text(161, y, label)
        d.span(x, end, y, "？" + unit if mode == "multiple" and not ask_ratio and i == hi_idx else f"{value:g}{unit}")
    if mode == "multiple":
        if ask_ratio:
            d.text(750, 291, "？倍")
            return
        y_hi = 142 + hi_idx * 296
        unit_span = ends[lo_idx] - x
        for i in range(1, int(max(a, b) / min(a, b))):
            pos = x + i * unit_span
            d.line((pos, y_hi - 22), (pos, y_hi + 22))
    else:
        for end, y in zip(ends, (142, 438)):
            for j in range(1, 6):
                pos = y + (290-y)*j/6
                d.line((end, pos-5), (end, pos+5), width=3)
        d.span(min(ends), max(ends), 290, "？" + unit)


def _objects(d, spec):
    values = spec["values"]
    # Identical symbols, in rows of at most ten. Each frame denotes one group.
    cols = 2 if len(values) in (2, 4) else 3
    height = 500 if len(values) <= 3 else 246
    width = 1440 // cols
    step = min(47, (height - 80) // ((int(max(values))+9)//10), (width-32)//10)
    for i, (value, label) in enumerate(zip(values, spec["labels"])):
        x, y = 30 + (i % cols)*width, 12 + (i // cols)*(height+12)
        d.line((x+10, y), (x+width-10, y), (x+width-10, y+height),
               (x+10, y+height), (x+10, y), width=3)
        d.text(x+width/2, y+42, label)
        count = int(value)
        per_row = min(10, count)
        if count > 10 and count % 6 == 0:
            per_row = 6 if count <= 18 else 9 if count % 9 == 0 else 8
        rows = (count + per_row-1)//per_row
        for j in range(count):
            dx = (j % per_row - (per_row-1)/2)*step
            dy = (j // per_row - (rows-1)/2)*step
            d.dot(x+width/2+dx, y+(height+64)/2+dy, step//3)


def quantity_assets(spec):
    recipe = _recipe(spec)
    d = _Drawing()
    (_segments if recipe["kind"] == "segment" else _objects)(d, recipe)
    info = PngImagePlugin.PngInfo()
    info.add_text("TutorOS-quantity", json.dumps(recipe, ensure_ascii=True, separators=(",", ":")))
    out = BytesIO()
    d.surface.canvas.crop((0, 0, 1500, 540)).save(out, "PNG", pnginfo=info, dpi=(300, 300))
    return out.getvalue(), ET.tostring(d.svg, encoding="utf-8")


def native_svg(raw):
    """Never accept arbitrary SVG from metadata. Rebuild only a matching local drawing."""
    if b"TutorOS-quantity" not in raw:
        return None
    try:
        with Image.open(BytesIO(raw), formats=("PNG",)) as im:
            recipe = im.info.get("TutorOS-quantity")
        if isinstance(recipe, str) and len(recipe) <= 2048:
            png, svg = quantity_assets(json.loads(recipe))
            if png == raw:
                return svg
    except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError, RecursionError):
        pass
    return None
