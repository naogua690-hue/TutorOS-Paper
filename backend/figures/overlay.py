"""Read the v1 image edit envelope. Only projected marks reach the renderer."""
import json
from io import BytesIO

from PIL import Image, ImageDraw, ImageOps

from backend.figures.canvas import make_drawing

TAG = "\n@paper-figure-v1:"


def project(image, audience):
    caption, sep, raw = str(image.get("alt") or "").partition(TAG)
    if not sep:
        return caption, {}
    try:
        layer = json.loads(raw)
    except (RecursionError, ValueError) as exc:
        raise ValueError("配图数据损坏，请重新编辑。") from exc
    if not isinstance(layer, dict) or layer.get("version") != image["asset_id"]:
        raise ValueError("配图已更换，请复核图片标注。")
    crop, marks = layer.get("crop"), layer.get("marks")
    valid = lambda n: type(n) in (float, int) and 0 <= n <= 100
    if (not isinstance(crop, list) or len(crop) != 4 or not all(valid(n) and n <= 45 for n in crop)
            or not isinstance(marks, list) or len(marks) > 40 or type(layer.get("gray")) is not bool):
        raise ValueError("请检查题图裁切和标注。")
    visible = []
    for mark in marks:
        if (not isinstance(mark, dict) or not all(valid(mark.get(k)) for k in ("x", "y"))
                or not isinstance(mark.get("text"), str) or len(mark["text"]) > 24
                or mark.get("audience") not in ("both", "teacher", "student")):
            raise ValueError("题图标注无效。")
        if mark["audience"] in ("both", "student" if audience == "student" else "teacher"):
            visible.append({k: mark[k] for k in ("x", "y", "text")})
    if not visible and not any(crop) and not layer["gray"]:
        return caption, {}
    return caption, {"overlay": {"marks": visible, "crop": crop, "gray": layer["gray"]}}


def composite(raw, layer):
    with Image.open(BytesIO(raw)) as src:
        img = ImageOps.exif_transpose(src).convert("RGBA")
    left, top, right, bottom = layer["crop"]
    w, h = img.size
    x, y = int(w*left/100), int(h*top/100)
    img = img.crop((x, y, max(x+1, int(w*(100-right)/100)), max(y+1, int(h*(100-bottom)/100))))
    base = Image.new("RGB", img.size, "white")
    base.paste(img, mask=img.getchannel("A"))
    if layer["gray"]:
        base = base.convert("L")
    if layer["marks"]:
        if max(base.size) < 1200:
            scale = 1200/max(base.size)
            base = base.resize(tuple(max(1, round(n*scale)) for n in base.size))
        draw = ImageDraw.Draw(base)
        font = make_drawing().measure_font.font_variant(size=max(10, round(base.width*.045)))
        for mark in layer["marks"]:
            text = mark["text"]
            anchor = (base.width*mark["x"]/100, base.height*mark["y"]/100)
            draw.text(anchor, text, anchor="mm", font=font, fill="black", stroke_width=max(1, font.size//15), stroke_fill="white")
    out = BytesIO()
    base.save(out, "PNG")
    return out.getvalue()
