"""Construction for subject diagrams."""
from __future__ import annotations

import math
import re
from backend.figures.numbers import _number


_VERTEX_NAME_RE = re.compile(r"^[A-Z][0-9']?$")


def _parse_vertex_tokens(text, known_points=None):
    """Split a compact point sequence like 'ABC' or 'A1BC' into vertex names."""
    if isinstance(text, (list, tuple)):
        return [str(item).strip() for item in text]
    raw = str(text).strip()
    if not raw:
        return []
    if known_points and raw in known_points:
        return [raw]
    tokens = re.findall(r"[A-Z][0-9']?", raw)
    if "".join(tokens) != raw:
        raise ValueError(f"顶点序列格式有误：{raw}")
    return tokens


def _v_unit(dx, dy):
    length = math.hypot(dx, dy)
    if length <= 1e-9:
        raise ValueError("线段端点不能重合。")
    return dx / length, dy / length


def _xy_pair(raw):
    if isinstance(raw, dict) and "x" in raw and "y" in raw:
        return _number(raw["x"]), _number(raw["y"])
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return _number(raw[0]), _number(raw[1])
    raise ValueError("坐标须为 [x, y] 或 {x, y} 格式。")


def _construct_geometry(spec):
    """Deterministically build world-coordinate points, edges, and circle info."""
    kind = spec["kind"]
    construct = spec.get("construct") if isinstance(spec.get("construct"), dict) else None
    circle_info = None
    world_points = {}
    edges = []
    automatic = []

    if kind == "circle":
        cx, cy = _xy_pair(spec.get("center", [0, 0]))
        radius = _number(spec["radius"])
        if radius <= 0:
            raise ValueError("圆的半径须为正。")
        center_name = str(spec.get("label", "O")).strip() or "O"
        world_points[center_name] = (cx, cy)
        circle_info = {"center_name": center_name, "center": (cx, cy), "radius": radius}

        # Support explicit named coordinate points on/inside a circle: [{"name":"A","x":...,"y":...}] or {"A":[x,y]}
        raw_circle_pts = spec.get("points")
        has_named_pts = False
        if isinstance(raw_circle_pts, list):
            for pt_item in raw_circle_pts:
                if isinstance(pt_item, dict) and pt_item.get("name"):
                    pname = str(pt_item["name"]).strip()
                    if pname and pname not in world_points:
                        world_points[pname] = _xy_pair(pt_item)
                        has_named_pts = True
        elif isinstance(raw_circle_pts, dict):
            for pname, pval in raw_circle_pts.items():
                pclean = str(pname).strip()
                if pclean and pclean not in world_points:
                    world_points[pclean] = _xy_pair(pval)
                    has_named_pts = True

        # Deterministic diameters passing strictly through center O
        diameters = []
        if spec.get("diameter"):
            diameters.append(spec["diameter"])
        for item in spec.get("diameters", []):
            diameters.append(item)
        for idx, d_item in enumerate(diameters):
            if isinstance(d_item, dict):
                d_edge = str(d_item.get("edge") or d_item.get("name") or "").strip()
                d_angle = _number(d_item.get("angle", idx * 45))
            else:
                d_edge = str(d_item).strip()
                d_angle = float(idx * 45)
            d_verts = _parse_vertex_tokens(d_edge)
            if len(d_verts) != 2 or d_verts[0] == d_verts[1]:
                raise ValueError("直径须由两个不同顶点组成。")
            rad = math.radians(d_angle)
            p1 = (cx + radius * math.cos(rad), cy + radius * math.sin(rad))
            p2 = (cx - radius * math.cos(rad), cy - radius * math.sin(rad))
            for v_name, pt in ((d_verts[0], p1), (d_verts[1], p2)):
                if v_name in world_points:
                    raise ValueError("圆上顶点名称不能重复。")
                world_points[v_name] = pt
            edges.append((d_verts[0], d_verts[1]))

        default_vertices = [] if (diameters or has_named_pts) else [{"name": "A", "angle": 0}]
        circumference = spec.get("vertices", default_vertices)
        first_circ_name = None
        for vertex in circumference:
            angle = math.radians(_number(vertex["angle"]))
            name = str(vertex["name"]).strip()
            if name in world_points:
                raise ValueError("圆上顶点名称不能重复。")
            world_points[name] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))
            if first_circ_name is None:
                first_circ_name = name

        raw_segments = spec.get("segments")
        if raw_segments is None:
            if not edges and first_circ_name:
                edges.append((center_name, first_circ_name))
        else:
            for seg in raw_segments:
                edges.append(seg)
    else:
        count = 3 if kind == "triangle" else 4
        if "points" in spec and spec["points"] is not None:
            coords = [tuple(map(_number, point)) for point in spec["points"]]
            names = [str(n).strip() for n in spec.get("labels", list("ABCD"[:count]))]
        elif construct is not None:
            coords, names = _build_polygon_from_construct(kind, construct, spec.get("labels"))
        else:
            raise ValueError("多边形需提供 points 或 construct 规格。")

        if len(coords) != count or len(set(coords)) != count:
            raise ValueError("请按绕图形一周的顺序填写互异顶点。")
        if len(names) != count or len(set(names)) != count:
            raise ValueError("顶点名称须与坐标一一对应。")
        for name, pt in zip(names, coords, strict=True):
            world_points[name] = pt
        edges = [(names[i - 1], names[i]) for i in range(count)]
        automatic = [(names[i - 1], name, names[(i + 1) % count]) for i, name in enumerate(names)]

    # Legacy auxiliary_points (now unified into world_points before bounding box transform)
    for name, point in spec.get("auxiliary_points", {}).items():
        v_name = str(name).strip()
        if v_name in world_points:
            raise ValueError("辅助点名称须唯一。")
        world_points[v_name] = tuple(map(_number, point))

    # Deterministic derived_points solved sequentially in world coordinates
    for item in spec.get("derived_points", []):
        if not isinstance(item, dict):
            raise ValueError("derived_points 项必须为对象。")
        v_name = str(item.get("name", "")).strip()
        if not v_name or v_name in world_points:
            raise ValueError(f"派生点名称缺失或重复：{v_name}")
        world_points[v_name] = _solve_derived_point(item, world_points, circle_info)

    if len(world_points) > 14 or not all(
        isinstance(name, str) and _VERTEX_NAME_RE.fullmatch(name) for name in world_points
    ):
        raise ValueError("几何顶点请用大写字母（可带单数字或撇号），最多 14 个。")

    return world_points, edges, automatic, circle_info


def _build_polygon_from_construct(kind, construct, labels_override=None):
    """Deterministically compute polygon vertices from geometric parameters."""
    ctype = str(construct.get("type") or construct.get("shape") or "").strip().lower()
    if kind == "triangle":
        names = list(labels_override or construct.get("labels") or ["A", "B", "C"])
        if ctype == "right_triangle":
            right_v = str(construct.get("right_vertex", names[2] if len(names) == 3 else "C")).strip()
            if "legs" in construct:
                a, b = map(_number, construct["legs"])
            elif "hypotenuse" in construct and "leg" in construct:
                c = _number(construct["hypotenuse"])
                a = _number(construct["leg"])
                if c <= a or a <= 0:
                    raise ValueError("直角三角形斜边必须大于直角边。")
                b = math.sqrt(c * c - a * a)
            else:
                raise ValueError("right_triangle 需提供 legs 或 hypotenuse+leg。")
            if a <= 0 or b <= 0:
                raise ValueError("直角三角形边长须为正。")
            if right_v not in names or len(names) != 3:
                raise ValueError("right_vertex 必须在三角形三个顶点中。")
            others = [n for n in names if n != right_v]
            mapping = {right_v: (0.0, 0.0), others[0]: (a, 0.0), others[1]: (0.0, b)}
            return [mapping[n] for n in names], names
        if ctype == "isosceles_triangle":
            base = _number(construct["base"])
            if base <= 0:
                raise ValueError("等腰三角形底边须为正。")
            if "height" in construct:
                h = _number(construct["height"])
            elif "leg" in construct:
                leg = _number(construct["leg"])
                if leg <= base / 2:
                    raise ValueError("等腰三角形腰长须大于底边一半。")
                h = math.sqrt(leg * leg - (base / 2) ** 2)
            elif "vertex_angle" in construct:
                ang = _number(construct["vertex_angle"])
                if not 0 < ang < 180:
                    raise ValueError("顶角须在 (0, 180) 内。")
                h = (base / 2) / math.tan(math.radians(ang / 2))
            else:
                h = base * 0.9
            if h <= 0:
                raise ValueError("等腰三角形高须为正。")
            return [(0.0, h), (-base / 2, 0.0), (base / 2, 0.0)], names
        if ctype == "equilateral_triangle":
            side = _number(construct.get("side", 6))
            if side <= 0:
                raise ValueError("等边三角形边长须为正。")
            return [(0.0, side * math.sqrt(3) / 2), (-side / 2, 0.0), (side / 2, 0.0)], names
        if ctype == "sss_triangle":
            ab, bc, ca = map(_number, construct["sides"])
            if min(ab, bc, ca) <= 0 or ab + bc <= ca or ab + ca <= bc or bc + ca <= ab:
                raise ValueError("三边长不满足三角形不等式。")
            # Place B at (0,0), C at (bc, 0), A above BC
            bx, by = 0.0, 0.0
            cx, cy = bc, 0.0
            ax = (ab * ab + bc * bc - ca * ca) / (2 * bc)
            ay_sq = max(0.0, ab * ab - ax * ax)
            return [(ax, math.sqrt(ay_sq)), (bx, by), (cx, cy)], names
        if ctype == "sas_triangle":
            s1, s2 = map(_number, construct["sides"])
            ang = _number(construct["angle"])
            if s1 <= 0 or s2 <= 0 or not 0 < ang < 180:
                raise ValueError("SAS 三角形边长须为正且夹角在 (0, 180) 内。")
            rad = math.radians(ang)
            return [(0.0, 0.0), (s1, 0.0), (s2 * math.cos(rad), s2 * math.sin(rad))], names
        raise ValueError(f"不支持的三角形构造类型：{ctype}")

    # quadrilateral
    names = list(labels_override or construct.get("labels") or ["A", "B", "C", "D"])
    if ctype == "rectangle":
        w, h = _number(construct.get("width", 8)), _number(construct.get("height", 5))
        if w <= 0 or h <= 0:
            raise ValueError("矩形宽高须为正。")
        return [(0.0, h), (0.0, 0.0), (w, 0.0), (w, h)], names
    if ctype == "square":
        s = _number(construct.get("side", 6))
        if s <= 0:
            raise ValueError("正方形边长须为正。")
        return [(0.0, s), (0.0, 0.0), (s, 0.0), (s, s)], names
    if ctype == "parallelogram":
        base = _number(construct.get("base", 8))
        side = _number(construct.get("side", 5))
        ang = _number(construct.get("angle", 65))
        if base <= 0 or side <= 0 or not 0 < ang < 180:
            raise ValueError("平行四边形参数非法。")
        dx, dy = side * math.cos(math.radians(ang)), side * math.sin(math.radians(ang))
        return [(dx, dy), (0.0, 0.0), (base, 0.0), (base + dx, dy)], names
    if ctype == "rhombus":
        if "diagonals" in construct:
            d1, d2 = map(_number, construct["diagonals"])
            if d1 <= 0 or d2 <= 0:
                raise ValueError("菱形对角线须为正。")
            return [(0.0, d2 / 2), (-d1 / 2, 0.0), (0.0, -d2 / 2), (d1 / 2, 0.0)], names
        side = _number(construct.get("side", 6))
        ang = _number(construct.get("angle", 60))
        if side <= 0 or not 0 < ang < 180:
            raise ValueError("菱形参数非法。")
        dx, dy = side * math.cos(math.radians(ang)), side * math.sin(math.radians(ang))
        return [(dx, dy), (0.0, 0.0), (side, 0.0), (side + dx, dy)], names
    if ctype == "trapezoid":
        bottom = _number(construct.get("bottom", construct.get("base", 8)))
        top = _number(construct.get("top", 4))
        h = _number(construct.get("height", 4))
        if bottom <= 0 or top <= 0 or h <= 0:
            raise ValueError("梯形参数须为正。")
        if construct.get("right"):
            offset = 0.0
        elif "offset" in construct:
            offset = _number(construct["offset"])
        else:
            offset = (bottom - top) / 2.0
        return [(offset, h), (0.0, 0.0), (bottom, 0.0), (offset + top, h)], names
    raise ValueError(f"不支持的四边形构造类型：{ctype}")


def _solve_derived_point(item, world_points, circle_info=None):
    """Compute a single derived point in world coordinates from existing points."""
    dkind = str(item.get("kind", "")).strip().lower()

    def get_edge(key):
        tokens = _parse_vertex_tokens(item[key], world_points)
        if len(tokens) != 2:
            raise ValueError(f"派生点参数 {key} 须为两个顶点。")
        return world_points[tokens[0]], world_points[tokens[1]]

    if dkind == "midpoint":
        a, b = get_edge("of" if "of" in item else "between")
        return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)

    if dkind == "ratio":
        a, b = get_edge("of" if "of" in item else "between")
        if "ratios" in item:
            r1, r2 = map(_number, item["ratios"])
            if r1 + r2 == 0:
                raise ValueError("比例分母不能为零。")
            t = r1 / (r1 + r2)
        else:
            t = _number(item["ratio"])
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    if dkind == "foot":
        p = world_points[str(item["from"]).strip()]
        a, b = get_edge("to")
        vx, vy = b[0] - a[0], b[1] - a[1]
        denom = vx * vx + vy * vy
        if denom <= 1e-12:
            raise ValueError("垂足目标线段端点重合。")
        t = ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / denom
        return (a[0] + t * vx, a[1] + t * vy)

    if dkind == "parallel":
        p = world_points[str(item["from"]).strip()]
        a, b = get_edge("along")
        dx, dy = b[0] - a[0], b[1] - a[1]
        if "length" in item:
            ux, uy = _v_unit(dx, dy)
            length = _number(item["length"])
            return (p[0] + ux * length, p[1] + uy * length)
        scale = _number(item.get("scale", 1.0))
        return (p[0] + dx * scale, p[1] + dy * scale)

    if dkind == "perpendicular":
        p = world_points[str(item["from"]).strip()]
        a, b = get_edge("to")
        ux, uy = _v_unit(b[0] - a[0], b[1] - a[1])
        side = _number(item.get("side", 1.0))
        length = _number(item["length"])
        nx, ny = (-uy, ux) if side >= 0 else (uy, -ux)
        return (p[0] + nx * length, p[1] + ny * length)

    if dkind == "intersection":
        lines = item["lines"]
        if not isinstance(lines, (list, tuple)) or len(lines) != 2:
            raise ValueError("intersection 须提供两条直线。")
        t1 = _parse_vertex_tokens(lines[0], world_points)
        t2 = _parse_vertex_tokens(lines[1], world_points)
        a, b = world_points[t1[0]], world_points[t1[1]]
        c, d = world_points[t2[0]], world_points[t2[1]]
        dx1, dy1 = b[0] - a[0], b[1] - a[1]
        dx2, dy2 = d[0] - c[0], d[1] - c[1]
        cross = dx1 * dy2 - dy1 * dx2
        if abs(cross) <= 1e-9:
            raise ValueError("两直线平行，无交点。")
        t = ((c[0] - a[0]) * dy2 - (c[1] - a[1]) * dx2) / cross
        return (a[0] + t * dx1, a[1] + t * dy1)

    if dkind == "reflect":
        p = world_points[str(item["point"]).strip()]
        a, b = get_edge("across")
        vx, vy = b[0] - a[0], b[1] - a[1]
        denom = vx * vx + vy * vy
        if denom <= 1e-12:
            raise ValueError("对称轴端点重合。")
        t = ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / denom
        fx, fy = a[0] + t * vx, a[1] + t * vy
        return (2.0 * fx - p[0], 2.0 * fy - p[1])

    if dkind == "circle_point":
        if not circle_info:
            raise ValueError("circle_point 仅适用于圆。")
        cx, cy = circle_info["center"]
        r = circle_info["radius"]
        rad = math.radians(_number(item["angle"]))
        return (cx + r * math.cos(rad), cy + r * math.sin(rad))

    raise ValueError(f"不支持的派生点类型：{dkind}")


def _normalize_edge_groups(raw, known_points):
    """Parse equal_segments / parallel_segments into list of (group_idx, [(u, v), ...])."""
    if not raw:
        return []
    groups = {}
    auto_group = 1
    for entry in raw:
        if isinstance(entry, dict):
            g = int(entry.get("group", 1))
            tokens = _parse_vertex_tokens(entry["edge"], known_points)
            if len(tokens) != 2:
                raise ValueError("边标记须包含两个顶点。")
            groups.setdefault(g, []).append((tokens[0], tokens[1]))
        elif isinstance(entry, (list, tuple)):
            g = auto_group
            auto_group += 1
            for edge_ref in entry:
                tokens = _parse_vertex_tokens(edge_ref, known_points)
                if len(tokens) != 2:
                    raise ValueError("边组内每项须包含两个顶点。")
                groups.setdefault(g, []).append((tokens[0], tokens[1]))
        else:
            raise ValueError("边标记组格式有误。")
    return sorted(groups.items(), key=lambda kv: kv[0])


def right_triangle_from_text(text):
    """Recover the actual two printed legs of a right triangle at C."""
    from backend.docx_helpers import normalize_math

    plain = normalize_math(text).replace("$", "")
    if not re.search(r"(?:\\angle|∠)(?:ACB|BCA|C)=90(?!\d)|直角在C", plain):
        return None
    legs = [re.search(rf"(?<![A-Za-z])(?:{edge}|{edge[::-1]})=(\d+(?:\.\d+)?)(?![\d./^])", plain)
            for edge in ("AC", "BC")]
    if any(match is None for match in legs):
        return None
    a, b = (float(match[1]) for match in legs)
    if not 0 < a <= 1000 or not 0 < b <= 1000:
        return None
    spec = {
        "kind": "triangle",
        "points": [[a, 0], [0, b], [0, 0]],
        "labels": ["A", "B", "C"],
        "right_angle": "C",
        "edge_labels": [{"edge": edge, "text": match[1]} for edge, match in zip(("AC", "BC"), legs)],
    }
    if re.search(r"CD\\perpAB|CD⊥AB|CD垂直于?AB", plain):
        spec.update(
            derived_points=[{"name": "D", "kind": "foot", "from": "C", "to": "AB"}],
            extra_segments=["CD"],
            right_angles=["CDA"],
        )
    return spec
