"""Fixed-layout classroom diagrams. All coordinates are 300 dpi canvas pixels."""
from backend.figures.numbers import _number


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise ValueError(f"请填写 1–{limit} 个可打印字符。")
    return value


def timeline(spec, s):
    events = spec["events"]
    if not isinstance(events, list) or not 2 <= len(events) <= 6:
        raise ValueError("时间轴需要 2–6 个事件。")
    dates = [_number(e["year"]) for e in events]
    if dates != sorted(set(dates)):
        raise ValueError("请按年份递增排列。")
    s.arrow((80, 450), (1430, 450))
    last = -1000
    for i, (date, event) in enumerate(zip(dates, events)):
        x = 210 + 1080 * (date-dates[0]) / (dates[-1]-dates[0])
        if x-last < 150:
            raise ValueError("事件过密，请缩小时间范围。")
        last = x
        sign = 1 if i % 2 else -1
        s.line([(x, 450), (x, 450+sign*136)], 5)
        s.draw.ellipse((x-10, 440, x+10, 460), fill=0)
        s.label((x, 450+sign*189), f"{date:g}", face=s.measure_font)
        s.label((x, 450+sign*260), _text(event["label"], 6), face=s.measure_font)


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
