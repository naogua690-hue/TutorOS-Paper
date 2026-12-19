"""Generate multi-resolution TutorOS Paper icons (assets/tutoros-paper.ico & web/public/favicon.ico).

Uses 1024x1024 supersampled Pillow rendering with crisp LANCZOS downsampling
across all 6 required layers: 16, 32, 48, 64, 128, and 256 px.
"""
from __future__ import annotations

import shutil
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_ICO = REPO_ROOT / "assets" / "tutoros-paper.ico"
PUBLIC_ICO = REPO_ROOT / "web" / "public" / "favicon.ico"
ICO_SIZES = (16, 32, 48, 64, 128, 256)


def _rounded_rect_mask(size: int, margin: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        (margin, margin, size - margin, size - margin),
        radius=radius,
        fill=255,
    )
    return mask


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def render_master_icon(size: int = 1024, *, compact: bool = False) -> Image.Image:
    """Render the TutorOS Paper folded-sheet + fountain-pen emblem at high resolution."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    s = size / 1024.0

    def p(x: float, y: float) -> tuple[float, float]:
        return (x * s, y * s)

    # 1. Rounded-square deep indigo / cyan-ink gradient background
    margin = int(round(36 * s))
    radius = int(round(220 * s))
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gpx = grad.load()
    c_tl = (36, 59, 107)   # #243B6B
    c_mid = (22, 38, 72)   # #162648
    c_br = (13, 47, 68)    # #0D2F44 (cyan-ink tint)
    denom = float(max(1, (size - 1) * 2))
    for y in range(size):
        for x in range(size):
            t = (x + y) / denom
            if t < 0.55:
                rgb = _lerp_color(c_tl, c_mid, t / 0.55)
            else:
                rgb = _lerp_color(c_mid, c_br, (t - 0.55) / 0.45)
            gpx[x, y] = (*rgb, 255)

    mask = _rounded_rect_mask(size, margin, radius)
    img.paste(grad, (0, 0), mask)

    # Subtle inner border highlight
    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.rounded_rectangle(
        (margin + 6 * s, margin + 6 * s, size - margin - 6 * s, size - margin - 6 * s),
        radius=max(1, int(round(214 * s))),
        outline=(125, 211, 252, 46),
        width=max(1, int(round(10 * s))),
    )
    # Soft ambient radial glow behind paper top-left (blurred for zero hard edge)
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse(
        (120 * s, 90 * s, 720 * s, 690 * s),
        fill=(56, 189, 248, 36),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=max(1.0, 90 * s)))
    img = Image.alpha_composite(img, glow)
    img = Image.alpha_composite(img, overlay)

    # 2. Drop shadow beneath the folded paper sheet
    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    fold = 165 * s
    px1, py1, px2, py2 = 228 * s, 162 * s, 756 * s, 858 * s
    s_off_y = 26 * s
    s_off_x = 10 * s
    sheet_shadow = [
        (px1 + s_off_x, py1 + 42 * s + s_off_y),
        (px2 - fold + s_off_x, py1 + s_off_y),
        (px2 + s_off_x, py1 + fold + s_off_y),
        (px2 + s_off_x, py2 + s_off_y),
        (px1 + s_off_x, py2 + s_off_y),
    ]
    sdraw.polygon(sheet_shadow, fill=(4, 10, 24, 115))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(1.0, 18 * s)))
    img = Image.alpha_composite(img, shadow)

    # 3. Main folded exam paper sheet (clean warm white with chamfered top-right fold)
    paper_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(paper_layer)
    sheet_pts = [
        (px1, py1),
        (px2 - fold, py1),
        (px2, py1 + fold),
        (px2, py2),
        (px1, py2),
    ]
    # Draw rounded feel for sheet by combining rectangles + corner polygon
    cr = 42 * s
    pdraw.rounded_rectangle((px1, py1, px2 - fold + cr, py1 + cr * 2), radius=cr, fill=(248, 250, 252, 255))
    pdraw.polygon(
        [
            (px1, py1 + cr),
            (px2 - fold, py1),
            (px2, py1 + fold),
            (px2, py2 - cr),
            (px2 - cr, py2),
            (px1 + cr, py2),
            (px1, py2 - cr),
        ],
        fill=(248, 250, 252, 255),
    )
    # Round bottom-left, bottom-right, and top-left corners cleanly
    pdraw.ellipse((px1, py1, px1 + cr * 2, py1 + cr * 2), fill=(248, 250, 252, 255))
    pdraw.ellipse((px1, py2 - cr * 2, px1 + cr * 2, py2), fill=(248, 250, 252, 255))
    pdraw.ellipse((px2 - cr * 2, py2 - cr * 2, px2, py2), fill=(248, 250, 252, 255))

    # Subtle bottom tint on sheet for tactile paper depth
    pdraw.polygon(
        [
            (px1 + cr, py2 - 14 * s),
            (px2 - cr, py2 - 14 * s),
            (px2 - cr, py2),
            (px1 + cr, py2),
        ],
        fill=(226, 232, 240, 255),
    )

    # Folded corner shadow
    pdraw.polygon(
        [
            (px2 - fold, py1 + fold),
            (px2, py1 + fold),
            (px2, py1 + fold + 28 * s),
            (px2 - fold + 10 * s, py1 + fold + 28 * s),
        ],
        fill=(203, 213, 225, 190),
    )

    # Folded corner flap (cyan-slate)
    pdraw.polygon(
        [
            (px2 - fold, py1),
            (px2, py1 + fold),
            (px2 - fold, py1 + fold),
        ],
        fill=(186, 214, 230, 255),
    )
    pdraw.line(
        [(px2 - fold, py1), (px2 - fold, py1 + fold), (px2, py1 + fold)],
        fill=(148, 179, 204, 180),
        width=max(1, int(round(6 * s))),
    )

    # 4. Header accent bar & ruled lines on the paper
    bar_h = (52 if compact else 40) * s
    pdraw.rounded_rectangle(
        (px1 + 66 * s, py1 + 92 * s, px2 - fold - 14 * s, py1 + 92 * s + bar_h),
        radius=bar_h / 2,
        fill=(20, 128, 140, 255),  # #14808C cyan-ink teal
    )

    line_h = (44 if compact else 32) * s
    line_specs = [
        (py1 + 220 * s, 396 * s, (30, 58, 95, 225)),
        (py1 + 318 * s, 376 * s, (71, 85, 105, 185)),
        (py1 + 416 * s, 290 * s, (71, 85, 105, 155)),
        (py1 + 514 * s, 220 * s, (100, 116, 139, 135)),
    ]
    if compact:
        line_specs = [
            (py1 + 225 * s, 386 * s, (30, 58, 95, 235)),
            (py1 + 355 * s, 315 * s, (51, 65, 85, 200)),
            (py1 + 485 * s, 210 * s, (100, 116, 139, 165)),
        ]
    for ly, lw, color in line_specs:
        pdraw.rounded_rectangle(
            (px1 + 66 * s, ly, px1 + 66 * s + lw, ly + line_h),
            radius=line_h / 2,
            fill=color,
        )

    # Small geometric square bullet beside first two lines (non-compact)
    if not compact:
        pdraw.rounded_rectangle(
            (px1 + 66 * s, py1 + 602 * s, px1 + 190 * s, py1 + 634 * s),
            radius=16 * s,
            fill=(20, 128, 140, 160),
        )

    img = Image.alpha_composite(img, paper_layer)

    # 5. Crisp geometric fountain pen / stylus overlapping bottom-right
    pen_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pend = ImageDraw.Draw(pen_layer)

    # Diagonal pen axis pointing down-left to (552, 742)
    # Pen shadow (soft blur so it stays grounded on the sheet)
    pen_shadow_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    psdraw = ImageDraw.Draw(pen_shadow_layer)
    pen_shadow = [
        p(548, 748),
        p(596, 616),
        p(824, 388),
        p(896, 460),
        p(668, 688),
    ]
    psdraw.polygon(pen_shadow, fill=(8, 18, 38, 110))
    pen_shadow_layer = pen_shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(1.0, 14 * s)))
    img = Image.alpha_composite(img, pen_shadow_layer)

    # Pen barrel (deep cyan-teal to indigo)
    barrel_dark = [
        p(622, 608),
        p(822, 408),
        p(864, 450),
        p(664, 650),
    ]
    barrel_light = [
        p(592, 578),
        p(792, 378),
        p(822, 408),
        p(622, 608),
    ]
    pend.polygon(barrel_light, fill=(28, 164, 178, 255))   # bright teal highlight
    pend.polygon(barrel_dark, fill=(13, 98, 114, 255))     # deep cyan-ink shadow

    # Pen end cap (gold-amber accent band + cap)
    cap_pts = [
        p(778, 392),
        p(816, 354),
        p(888, 426),
        p(850, 464),
    ]
    pend.polygon(cap_pts, fill=(43, 77, 130, 255))
    band_pts = [
        p(762, 408),
        p(784, 386),
        p(856, 458),
        p(834, 480),
    ]
    pend.polygon(band_pts, fill=(245, 188, 72, 255))

    # Collar separating barrel and nib
    collar_pts = [
        p(584, 586),
        p(600, 570),
        p(672, 642),
        p(656, 658),
    ]
    pend.polygon(collar_pts, fill=(245, 188, 72, 255))

    # Nib body (warm off-white / silver-gold split)
    nib_left = [
        p(528, 728),
        p(584, 586),
        p(620, 622),
    ]
    nib_right = [
        p(528, 728),
        p(620, 622),
        p(656, 658),
    ]
    pend.polygon(nib_left, fill=(254, 243, 199, 255))
    pend.polygon(nib_right, fill=(234, 179, 8, 255))

    # Nib slit & breather hole
    slit_w = max(1, int(round((14 if compact else 10) * s)))
    pend.line([p(528, 728), p(598, 658)], fill=(22, 38, 72, 255), width=slit_w)
    hole_r = (20 if compact else 15) * s
    pend.ellipse(
        (598 * s - hole_r, 658 * s - hole_r, 598 * s + hole_r, 658 * s + hole_r),
        fill=(22, 38, 72, 255),
    )

    # Crisp outline around pen nib for legibility at 16px
    img = Image.alpha_composite(img, pen_layer)
    return img


def write_multi_res_ico(out_path: Path) -> None:
    """Write a true multi-resolution ICO containing PNG-compressed layers for all 6 sizes."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    master_std = render_master_icon(1024, compact=False)
    master_small = render_master_icon(1024, compact=True)

    # Pack PNG-encoded frames directly inside ICO container so every single size
    # (16, 32, 48, 64, 128, 256) is guaranteed present and crystal clear.
    import io

    frames: list[tuple[int, bytes]] = []
    for sz in ICO_SIZES:
        src = master_small if sz <= 32 else master_std
        resized = src.resize((sz, sz), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG")
        frames.append((sz, buf.getvalue()))

    header = struct.pack("<HHH", 0, 1, len(frames))
    dir_entries = bytearray()
    payload = bytearray()
    offset = 6 + 16 * len(frames)

    for sz, png_bytes in frames:
        dim_byte = 0 if sz >= 256 else sz
        dir_entries.extend(
            struct.pack(
                "<BBBBHHII",
                dim_byte,
                dim_byte,
                0,
                0,
                1,
                32,
                len(png_bytes),
                offset,
            )
        )
        payload.extend(png_bytes)
        offset += len(png_bytes)

    out_path.write_bytes(header + bytes(dir_entries) + bytes(payload))


def main() -> None:
    write_multi_res_ico(ASSETS_ICO)
    PUBLIC_ICO.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ASSETS_ICO, PUBLIC_ICO)
    print(f"Generated {ASSETS_ICO} ({ASSETS_ICO.stat().st_size} bytes)")
    print(f"Synced    {PUBLIC_ICO} ({PUBLIC_ICO.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
