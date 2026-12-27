"""Geometry for subject diagrams."""
from __future__ import annotations

import math
from backend.figures.canvas import Drawing
from backend.figures.construction import (
    _construct_geometry,
    _normalize_edge_groups,
    _parse_vertex_tokens,
)


def draw_geometry(spec: dict, surface: Drawing) -> None:
    canvas = surface.canvas
    draw = surface.draw
    title_font = surface.title_font
    vertex_font = surface.vertex_font
    measure_font = surface.measure_font
    label = surface.label
    line = surface.line
    transform = surface.transform
    world_points, raw_edges, automatic, circle_info = _construct_geometry(spec)
    all_xs = [pt[0] for pt in world_points.values()]
    all_ys = [pt[1] for pt in world_points.values()]
    if circle_info:
        cx, cy = circle_info["center"]
        r = circle_info["radius"]
        all_xs.extend([cx - r * 1.15, cx + r * 1.15])
        all_ys.extend([cy - r * 1.15, cy + r * 1.15])
    min_x, max_x = min(all_xs), max(all_xs)
    min_y, max_y = min(all_ys), max(all_ys)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    pad_x = span_x * 0.10
    pad_y = span_y * 0.10
    xy = transform([min_x - pad_x, max_x + pad_x], [min_y - pad_y, max_y + pad_y], equal=True)
    points = {name: xy(*pt) for name, pt in world_points.items()}

    if circle_info:
        cx, cy = circle_info["center"]
        r = circle_info["radius"]
        center = points[circle_info["center_name"]]
        p_tl = xy(cx - r, cy + r)
        p_br = xy(cx + r, cy - r)
        radius_px = abs(p_br[0] - p_tl[0]) / 2.0
        fig_span = radius_px * 2.0
    else:
        pxs = [p[0] for p in points.values()]
        pys = [p[1] for p in points.values()]
        center = (sum(pxs) / len(pxs), sum(pys) / len(pys))
        fig_span = max(max(pxs) - min(pxs), max(pys) - min(pys), 1.0)
        radius_px = 0.0

    base_w = max(4, min(6, int(round(fig_span / 130.0))))

    # Normalize solid vs dashed segments
    dashed_keys = set()
    for d_seg in spec.get("dashed_segments", []):
        toks = _parse_vertex_tokens(d_seg, points)
        if len(toks) != 2:
            raise ValueError("虚线段须包含两个顶点。")
        dashed_keys.add(tuple(sorted(toks)))

    solid_edges = []
    dashed_edges = []
    seen_edges = set()
    for raw_seg in [*raw_edges, *spec.get("extra_segments", [])]:
        if isinstance(raw_seg, dict):
            toks = _parse_vertex_tokens(raw_seg["edge"], points)
            is_dashed = str(raw_seg.get("style", "")).lower() == "dashed"
        elif isinstance(raw_seg, (list, tuple)) and len(raw_seg) == 2:
            toks = [str(raw_seg[0]).strip(), str(raw_seg[1]).strip()]
            is_dashed = False
        else:
            toks = _parse_vertex_tokens(raw_seg, points)
            is_dashed = False
        if len(toks) != 2 or toks[0] not in points or toks[1] not in points:
            raise ValueError(f"线段端点不存在：{raw_seg}")
        key = tuple(sorted(toks))
        if key in seen_edges:
            continue
        seen_edges.add(key)
        if is_dashed or key in dashed_keys:
            dashed_edges.append((toks[0], toks[1]))
        else:
            solid_edges.append((toks[0], toks[1]))
    for d_seg in spec.get("dashed_segments", []):
        toks = _parse_vertex_tokens(d_seg, points)
        key = tuple(sorted(toks))
        if key not in seen_edges:
            seen_edges.add(key)
            dashed_edges.append((toks[0], toks[1]))

    def draw_dashed_line(p1, p2, width=4, dash=18, gap=12):
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        total = math.hypot(dx, dy)
        if total <= 1e-6:
            return
        ux, uy = dx / total, dy / total
        pos = 0.0
        while pos < total:
            end_pos = min(total, pos + dash)
            s = (p1[0] + ux * pos, p1[1] + uy * pos)
            e = (p1[0] + ux * end_pos, p1[1] + uy * end_pos)
            line((s, e), width)
            pos += dash + gap

    if circle_info:
        draw.ellipse((*p_tl, *p_br), outline=0, width=base_w)

    for left, right in solid_edges:
        line((points[left], points[right]), base_w)
    for left, right in dashed_edges:
        draw_dashed_line(points[left], points[right], width=max(3, base_w - 1))

    # Rule 1: solid center dot for circle center O
    if circle_info:
        dot_r = max(5, min(9, int(round(radius_px * 0.025))))
        draw.ellipse(
            (center[0] - dot_r, center[1] - dot_r, center[0] + dot_r, center[1] + dot_r),
            fill=0,
        )

    if spec.get("title"):
        label((48, 36), spec["title"], anchor="lm", face=title_font)

    def unit(dx, dy):
        length = math.hypot(dx, dy)
        if not length:
            raise ValueError("线段端点不能重合。")
        return dx / length, dy / length

    def near(point, direction, distance):
        return tuple(value + vector * distance for value, vector in zip(point, direction))

    def rotate(direction, degrees):
        rad = math.radians(degrees)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        return (
            direction[0] * cos_a - direction[1] * sin_a,
            direction[0] * sin_a + direction[1] * cos_a,
        )

    def annotation(point, direction, value, font, distances, *, extra_angles=(25, -25, 50, -50, 90, -90, 180)):
        text = str(value)[:28]
        directions = [direction, *(rotate(direction, deg) for deg in extra_angles)]
        for idx, candidate_dir in enumerate(directions):
            use_distances = distances if idx == 0 else distances[:2]
            for distance in use_distances:
                at = near(point, candidate_dir, distance)
                left, top, right, bottom = draw.textbbox(at, text, font=font, anchor="mm")
                bounds = (int(left) - 5, int(top) - 5, math.ceil(right) + 5, math.ceil(bottom) + 5)
                if (
                    bounds[0] >= 0
                    and bounds[1] >= 0
                    and bounds[2] <= canvas.width
                    and bounds[3] <= canvas.height
                    and canvas.crop(bounds).getextrema()[0] >= 240
                ):
                    label(at, text, face=font)
                    return
        label(near(point, direction, distances[0]), text, face=font, halo=True)

    def rays(angle):
        tokens = _parse_vertex_tokens(angle, points)
        if len(tokens) != 3:
            raise ValueError(f"角标记须包含三个顶点：{angle}")
        a, b, c = (points[name] for name in tokens)
        u = unit(a[0] - b[0], a[1] - b[1])
        v = unit(c[0] - b[0], c[1] - b[1])
        return tokens, b, u, v, math.hypot(a[0] - b[0], a[1] - b[1]), math.hypot(c[0] - b[0], c[1] - b[1])

    def right_box(angle, *, explicit=True):
        tokens, b, left, right, len_u, len_v = rays(angle)
        if abs(left[0] * right[0] + left[1] * right[1]) > 0.015:
            if explicit:
                raise ValueError("直角标注与声明坐标不一致。")
            return None
        if (left[0], left[1]) > (right[0], right[1]):
            left, right = right, left
        box_size = max(14, min(32, int(round(min(len_u, len_v) * 0.14))))
        box_w = max(2, min(4, int(round(box_size * 0.14))))
        start, end = near(b, left, box_size), near(b, right, box_size)
        line((start, near(start, right, box_size), end), box_w)
        return (tokens[1], tuple(sorted((tokens[0], tokens[2]))))

    # Rule 1: ONLY draw explicitly declared right angles (never leak unproved right angles)
    marked_right = set()
    if spec.get("auto_right_angles"):
        for angle in automatic:
            key = right_box(angle, explicit=False)
            if key:
                marked_right.add(key)

    requested_right = list(spec.get("right_angles", []))
    if spec.get("right_angle"):
        target_v = str(spec["right_angle"]).strip()
        if len(_parse_vertex_tokens(target_v, points)) == 3:
            requested_right.append(target_v)
        else:
            matched = [angle for angle in automatic if angle[1] == target_v]
            if not matched:
                raise ValueError("直角顶点不在图形顶点中。")
            requested_right.append(matched[0])

    for angle in requested_right:
        tokens = _parse_vertex_tokens(angle, points)
        if len(tokens) == 1:
            matched = [a for a in automatic if a[1] == tokens[0]]
            if not matched:
                raise ValueError("直角顶点不在图形顶点中。")
            tokens = list(matched[0])
        key = (tokens[1], tuple(sorted((tokens[0], tokens[2]))))
        if key not in marked_right:
            right_box(tokens, explicit=True)
            marked_right.add(key)

    # Rule 3: grouped equal-length tick marks (known-only, geometrically verified)
    for group_idx, seg_list in _normalize_edge_groups(spec.get("equal_segments"), points):
        lengths = [math.hypot(points[u][0] - points[v][0], points[u][1] - points[v][1]) for u, v in seg_list]
        if len(lengths) >= 2:
            max_l, min_l = max(lengths), min(lengths)
            if max_l > 0 and (max_l - min_l) / max_l > 0.03:
                raise ValueError("等长标记与声明坐标不一致。")
        tick_count = max(1, min(3, group_idx))
        tick_w = max(2, base_w - 2)
        for u, v in seg_list:
            a, b = points[u], points[v]
            seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
            ux, uy = unit(b[0] - a[0], b[1] - a[1])
            nx, ny = -uy, ux
            half_tick = max(8.0, min(14.0, seg_len * 0.055))
            spacing = max(7.0, min(11.0, seg_len * 0.04))
            mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            for k in range(tick_count):
                shift = (k - (tick_count - 1) / 2.0) * spacing
                cx_t, cy_t = mid[0] + ux * shift, mid[1] + uy * shift
                line(((cx_t - nx * half_tick, cy_t - ny * half_tick),
                      (cx_t + nx * half_tick, cy_t + ny * half_tick)), tick_w)

    # Rule 3: grouped parallel chevron marks (known-only, geometrically verified)
    for group_idx, seg_list in _normalize_edge_groups(spec.get("parallel_segments"), points):
        ref_u = None
        chev_count = max(1, min(2, group_idx))
        chev_w = max(2, base_w - 2)
        for u, v in seg_list:
            a, b = points[u], points[v]
            seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
            ux, uy = unit(b[0] - a[0], b[1] - a[1])
            if ref_u is None:
                ref_u = (ux, uy)
            else:
                if abs(ref_u[0] * uy - ref_u[1] * ux) > 0.025:
                    raise ValueError("平行标记与声明坐标不一致。")
                if ref_u[0] * ux + ref_u[1] * uy < 0:
                    ux, uy = -ux, -uy
            nx, ny = -uy, ux
            wing = max(9.0, min(14.0, seg_len * 0.06))
            spacing = max(9.0, min(13.0, seg_len * 0.05))
            mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            for k in range(chev_count):
                shift = (k - (chev_count - 1) / 2.0) * spacing
                tip = (mid[0] + ux * (shift + wing * 0.4), mid[1] + uy * (shift + wing * 0.4))
                back1 = (tip[0] - ux * wing + nx * wing * 0.65, tip[1] - uy * wing + ny * wing * 0.65)
                back2 = (tip[0] - ux * wing - nx * wing * 0.65, tip[1] - uy * wing - ny * wing * 0.65)
                line((back1, tip, back2), chev_w)

    # Vertex labels
    for name, point in points.items():
        dx, dy = point[0] - center[0], point[1] - center[1]
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            direction = (-0.707, 0.707)
            annotation(point, direction, name, vertex_font, (38, 52, 66))
        else:
            direction = unit(dx, dy)
            annotation(point, direction, name, vertex_font, (46, 60, 74))

    def interior_points_on_segment(u_name, v_name):
        a, b = points[u_name], points[v_name]
        vx, vy = b[0] - a[0], b[1] - a[1]
        seg_len_sq = vx * vx + vy * vy
        seg_len = math.sqrt(seg_len_sq)
        if seg_len <= 1e-6:
            return []
        tol = max(6.0, 0.015 * seg_len)
        hits = []
        for p_name, pt in points.items():
            if p_name in (u_name, v_name):
                continue
            t = ((pt[0] - a[0]) * vx + (pt[1] - a[1]) * vy) / seg_len_sq
            if 0.05 < t < 0.95:
                proj_x, proj_y = a[0] + t * vx, a[1] + t * vy
                if math.hypot(pt[0] - proj_x, pt[1] - proj_y) <= tol:
                    hits.append(p_name)
        return hits

    def draw_dimension_annotation(a, b, normal, text):
        ux, uy = unit(b[0] - a[0], b[1] - a[1])
        nx, ny = normal
        dim_w = max(2, base_w - 3)
        # Pick cleanest outer offset distance
        chosen_off = 72.0
        for cand_off in (68.0, 88.0, 108.0):
            mid_c = ((a[0] + b[0]) / 2.0 + nx * cand_off, (a[1] + b[1]) / 2.0 + ny * cand_off)
            l_b, t_b, r_b, b_b = draw.textbbox(mid_c, text, font=measure_font, anchor="mm")
            box = (int(l_b) - 6, int(t_b) - 6, math.ceil(r_b) + 6, math.ceil(b_b) + 6)
            if (
                box[0] >= 12
                and box[1] >= 12
                and box[2] <= canvas.width - 12
                and box[3] <= canvas.height - 12
                and canvas.crop(box).getextrema()[0] >= 240
            ):
                chosen_off = cand_off
                break
        p1 = (a[0] + nx * chosen_off, a[1] + ny * chosen_off)
        p2 = (b[0] + nx * chosen_off, b[1] + ny * chosen_off)
        # Extension lines (with small gap from endpoints)
        ext_gap = 10.0
        ext_over = 10.0
        for base_pt in (a, b):
            s_pt = (base_pt[0] + nx * ext_gap, base_pt[1] + ny * ext_gap)
            e_pt = (base_pt[0] + nx * (chosen_off + ext_over), base_pt[1] + ny * (chosen_off + ext_over))
            draw.line((s_pt, e_pt), fill=60, width=dim_w)
        # Dimension line
        draw.line((p1, p2), fill=0, width=dim_w)
        # Crisp arrowheads at both ends
        ah_len, ah_w = 14.0, 5.5
        draw.polygon(
            [
                p1,
                (p1[0] + ux * ah_len + nx * ah_w, p1[1] + uy * ah_len + ny * ah_w),
                (p1[0] + ux * ah_len - nx * ah_w, p1[1] + uy * ah_len - ny * ah_w),
            ],
            fill=0,
        )
        draw.polygon(
            [
                p2,
                (p2[0] - ux * ah_len + nx * ah_w, p2[1] - uy * ah_len + ny * ah_w),
                (p2[0] - ux * ah_len - nx * ah_w, p2[1] - uy * ah_len - ny * ah_w),
            ],
            fill=0,
        )
        mid_pt = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0)
        label(mid_pt, text, face=measure_font, halo=True)

    # Rule 2: outer full-length dimension annotation when segment has midpoint/splitting point
    for mark in spec.get("edge_labels", []):
        toks = _parse_vertex_tokens(mark["edge"], points)
        if len(toks) != 2:
            raise ValueError(f"边长标注端点有误：{mark['edge']}")
        u_name, v_name = toks
        a, b = points[u_name], points[v_name]
        middle = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        normal = unit(a[1] - b[1], b[0] - a[0])
        side_dot = sum((v_c - c_c) * n_c for v_c, c_c, n_c in zip(middle, center, normal))
        if side_dot < -1e-6:
            normal = (-normal[0], -normal[1])
        elif abs(side_dot) <= 1e-6:
            # Segment passes through center (e.g. diameter): prefer side pointing down/right if free
            if normal[1] < 0:
                normal = (-normal[0], -normal[1])
        style = str(mark.get("style", "auto")).strip().lower()
        has_split = bool(interior_points_on_segment(u_name, v_name))
        if style == "dimension" or (style != "offset" and has_split):
            draw_dimension_annotation(a, b, normal, str(mark["text"])[:28])
        else:
            annotation(middle, normal, mark["text"], measure_font, (38, 56, 74, 94, -38, -56, -74))

    for mark in spec.get("angle_labels", []):
        angle, value = mark["angle"], str(mark["text"])
        tokens, b, u, v, _, _ = rays(angle)
        if value.strip() in {"90°", "90"}:
            key = (tokens[1], tuple(sorted((tokens[0], tokens[2]))))
            if key not in marked_right:
                right_box(tokens, explicit=True)
                marked_right.add(key)
            continue
        bisector_x, bisector_y = u[0] + v[0], u[1] + v[1]
        if math.hypot(bisector_x, bisector_y) < 1e-6:
            bisector = (-u[1], u[0])
        else:
            bisector = unit(bisector_x, bisector_y)
        annotation(b, bisector, value, measure_font, (115, 95, 135, 155))
