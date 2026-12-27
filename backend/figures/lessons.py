"""Fixed-layout classroom diagrams. All coordinates are 300 dpi canvas pixels."""
import re
from backend.figures.numbers import _number


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise ValueError(f"请填写 1–{limit} 个可打印字符。")
    return value


def _parse_year(value):
    if type(value) in (int, float):
        return _number(value)
    if isinstance(value, str):
        s = value.strip()
        m = re.fullmatch(r"(?:公元前\s*)?([+-]?\d{1,5})(?:\s*年)?", s)
        if m:
            y = float(m.group(1))
            if s.startswith("公元前"):
                y = -abs(y)
            return _number(y)
        decade = re.fullmatch(r"([1-9]\d?)\s*世纪\s*([1-9]0)\s*年代", s)
        if decade:
            return (int(decade[1]) - 1) * 100 + int(decade[2])
    raise ValueError("时间轴请使用年份或年代，如 1840年、19世纪60年代。")


def timeline(spec, s):
    events = spec["events"]
    if not isinstance(events, list) or not 2 <= len(events) <= 6:
        raise ValueError("时间轴需要 2–6 个事件。")
    dates = [_parse_year(e["year"]) for e in events]
    if dates != sorted(set(dates)):
        raise ValueError("请按年份递增排列。")
    s.arrow((80, 450), (1430, 450))
    span = dates[-1] - dates[0]
    prop_xs = [210 + 1080 * (d - dates[0]) / span for d in dates]
    min_gap = min(prop_xs[i + 1] - prop_xs[i] for i in range(len(prop_xs) - 1))
    # Decades are approximate. Do not imply an exact date or a time scale.
    if min_gap < 205 or any("年代" in str(e["year"]) for e in events):
        s.label((750, 858), "按先后顺序排列，间距不代表时长", face=s.small_font)
        xs = [210 + 1080 * i / (len(dates) - 1) for i in range(len(dates))]
    else:
        xs = prop_xs
    for i, (x, date, event) in enumerate(zip(xs, dates, events)):
        sign = 1 if i % 2 else -1
        s.line([(x, 450), (x, 450+sign*136)], 5)
        s.draw.ellipse((x-10, 440, x+10, 460), fill=0)
        year_txt = re.sub(r"\s+", "", str(event["year"])) if isinstance(event["year"], str) else f"{date:g}"
        s.label((x, 450+sign*163), year_txt, face=s.measure_font)
        lbl = _text(str(event["label"]).strip(), 14)
        # Keep the two rows of events clear of adjacent labels and page edges.
        width = min(2*x, 2*(1500-x), 396)
        face = s.title_font if s.draw.textlength(lbl, font=s.title_font) <= width else s.measure_font
        if s.draw.textlength(lbl, font=face) > width:
            mid = (len(lbl) + 1) // 2
            lines = [lbl[:mid], lbl[mid:]]
        else:
            lines = [lbl]
        top = 450 + sign*255 - (len(lines)-1)*31
        for row, text in enumerate(lines):
            s.label((x, top+62*row), text, face=face)


def meter(spec, s):
    low, high, value = map(_number, (spec["min"], spec["max"], spec["value"]))
    if not low < high or not low <= value <= high or any(len(f"{v:g}") > 7 for v in (low, high)):
        raise ValueError("请核对仪表量程和读数。")
    s.draw.rounded_rectangle((75, 105, 1425, 785), 50, outline=0, width=7)
    s.label((750, 208), _text(spec["unit"], 8), face=s.vertex_font)
    s.line([(210, 480), (1290, 480)], 6)
    for i in range(21):
        x = 210+54*i
        s.line([(x, 480), (x, 395 if i % 5 == 0 else 438)], 5)
        if i % 5 == 0:
            s.label((x, 340), f"{low+(high-low)*i/20:g}", face=s.measure_font)
    x = 210 + 1080*(value-low)/(high-low)
    s.arrow((x, 670), (x, 488), vertical=True)


def circuit(spec, s):
    if type(spec.get("closed")) is not bool:
        raise ValueError("请明确开关状态。")
    s.line([(718, 685), (230, 685), (230, 220), (440, 220)], 7)
    s.line([(655, 220), (940, 220)], 7)
    s.line([(1100, 220), (1270, 220), (1270, 685), (782, 685)], 7)
    for x, h in [(718, 96), (782, 48)]:
        s.line([(x, 685-h), (x, 685+h)], 9)
    for x in (440, 655):
        s.draw.ellipse((x-12, 208, x+12, 232), fill=0)
    s.line([(440, 220), (655, 220) if spec["closed"] else (630, 120)], 8)
    s.draw.ellipse((940, 140, 1100, 300), outline=0, width=6)
    for d in (-56, 56):
        s.line([(964, 220+d), (1076, 220-d)], 6)
    for point, text in [((535, 315), "S"), ((1020, 375), "L"), ((645, 600), "+")]:
        s.label(point, text, face=s.vertex_font)


def ticket(spec, s):
    s.draw.rounded_rectangle((120, 100, 1380, 800), 36, outline=0, width=6)
    s.line([(120, 290), (1380, 290)], 4)
    s.label((750, 195), _text(spec["event"], 24), face=s.vertex_font)
    for i, key in enumerate(("date", "time", "seat", "price")):
        y = 380 + i*110
        s.label((230, y), key.upper(), anchor="lm", face=s.vertex_font)
        s.label((1250, y), _text(spec[key], 18), anchor="rm", face=s.vertex_font)
