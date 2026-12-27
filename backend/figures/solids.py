"""Solids for subject diagrams."""
from __future__ import annotations

import math
from backend.figures.canvas import Drawing
from backend.figures.construction import _parse_vertex_tokens, _solve_derived_point
from backend.figures.numbers import _number


def draw_solids(spec: dict, surface: Drawing) -> None:
    small_font = surface.small_font
    title_font = surface.title_font
    label = surface.label
    place_free = surface.place_free
    line = surface.line
    transform = surface.transform
    shape = str(spec.get("shape", "cube")).strip().lower()
    def proj(x3, y3, z3):
        return (x3 - 0.38 * y3, z3 - 0.34 * y3)

    pts3 = {}
    solid_segs = []
    dashed_segs = []
    if shape in {"cube", "cuboid"}:
        lx = _number(spec.get("lx", spec.get("side", 4)))
        ly = _number(spec.get("ly", spec.get("side", 4)))
        lz = _number(spec.get("lz", spec.get("side", 4)))
        if min(lx, ly, lz) <= 0:
            raise ValueError("长方体棱长须为正。")
        pts3 = {
            "A": (0, ly, 0), "B": (lx, ly, 0), "C": (lx, 0, 0), "D": (0, 0, 0),
            "A1": (0, ly, lz), "B1": (lx, ly, lz), "C1": (lx, 0, lz), "D1": (0, 0, lz),
        }
        solid_segs = ["AB", "BC", "A1B1", "B1C1", "C1D1", "D1A1", "AA1", "BB1", "CC1"]
        dashed_segs = ["AD", "DC", "DD1"]
    elif shape == "pyramid":
        base = _number(spec.get("base", 4))
        height = _number(spec.get("height", 4.5))
        if base <= 0 or height <= 0:
            raise ValueError("棱锥底边与高须为正。")
        pts3 = {
            "A": (0, base, 0), "B": (base, base, 0), "C": (base, 0, 0), "D": (0, 0, 0),
            "P": (base / 2, base / 2, height), "O": (base / 2, base / 2, 0),
        }
        solid_segs = ["AB", "BC", "PA", "PB", "PC"]
        dashed_segs = ["AD", "DC", "PD", "PO"]
    elif shape == "triangular_prism":
        base = _number(spec.get("base", 4))
        height = _number(spec.get("height", 5))
        if base <= 0 or height <= 0:
            raise ValueError("三棱柱参数须为正。")
        h_tri = base * math.sqrt(3) / 2
        pts3 = {
            "A": (0, h_tri, 0), "B": (base, h_tri, 0), "C": (base / 2, 0, 0),
            "A1": (0, h_tri, height), "B1": (base, h_tri, height), "C1": (base / 2, 0, height),
        }
        solid_segs = ["AB", "A1B1", "B1C1", "C1A1", "AA1", "BB1", "CC1"]
        dashed_segs = ["AC", "BC"]
    else:
        raise ValueError(f"不支持的立体几何体：{shape}")

    world2d = {k: proj(*v) for k, v in pts3.items()}
    for item in spec.get("derived_points", []):
        if isinstance(item, dict) and item.get("name"):
            world2d[str(item["name"]).strip()] = _solve_derived_point(item, world2d)
    xs = [p[0] for p in world2d.values()]
    ys = [p[1] for p in world2d.values()]
    pad_x = max(max(xs) - min(xs), 1.0) * 0.14
    pad_y = max(max(ys) - min(ys), 1.0) * 0.14
    xy = transform([min(xs) - pad_x, max(xs) + pad_x], [min(ys) - pad_y, max(ys) + pad_y], equal=True)
    pts2d = {k: xy(*v) for k, v in world2d.items()}
    c2d = (sum(p[0] for p in pts2d.values()) / len(pts2d), sum(p[1] for p in pts2d.values()) / len(pts2d))

    def draw_seg_list(seg_items, is_dashed):
        for s_item in seg_items:
            toks = _parse_vertex_tokens(s_item, pts2d)
            if len(toks) != 2:
                continue
            p1, p2 = pts2d[toks[0]], pts2d[toks[1]]
            if not is_dashed:
                line((p1, p2), 5)
            else:
                dx, dy = p2[0] - p1[0], p2[1] - p1[1]
                tot = math.hypot(dx, dy)
                if tot > 1e-6:
                    ux, uy = dx / tot, dy / tot
                    pos = 0.0
                    while pos < tot:
                        end_p = min(tot, pos + 16)
                        line(((p1[0] + ux * pos, p1[1] + uy * pos), (p1[0] + ux * end_p, p1[1] + uy * end_p)), 3)
                        pos += 28

    draw_seg_list(solid_segs, False)
    draw_seg_list(dashed_segs, True)
    draw_seg_list(spec.get("extra_segments", []), False)
    draw_seg_list(spec.get("dashed_segments", []), True)
    for name, pt in pts2d.items():
        dx, dy = pt[0] - c2d[0], pt[1] - c2d[1]
        length = math.hypot(dx, dy)
        d_vec = (dx / length, dy / length) if length > 1e-6 else (-0.7, 0.7)
        place_free([((pt[0] + d_vec[0] * 34, pt[1] + d_vec[1] * 34), "mm"),
                    ((pt[0] + 28, pt[1] - 28), "mm")], name, face=small_font, halo=True, fallback=True)
    if spec.get("title"):
        label((48, 36), spec["title"], anchor="lm", face=title_font)
