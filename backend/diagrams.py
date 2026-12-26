"""Declarative diagram contract validation, sanitization, and local asset rendering."""
from io import BytesIO
import re

from PIL import Image

from backend.subject_diagrams import render as render_subject_diagram


STUDENT_ONLY_IMG_PREFIX = "【学生题图】"
TEACHER_ONLY_IMG_PREFIX = "【教师解析图】"

_PROOF_SPLIT_RE = re.compile(r"(?:求证|证明|试说明|判断|探究)[^。！？\n]*")
_INTERCEPT_ASK_RE = re.compile(
    r"(?:与\s*(?:x|y|坐标)\s*轴.*交[于点]|求.*(?:交点|顶点|三点|两点|各点|[A-H](?:[、,，和及][A-H])+).*坐标|求.*截距|坐标轴交点)"
)
_REFERS_TO_FIGURE_RE = re.compile(r"如图|下图|图所示|根据图像|由图|图中")
_COORD_LABEL_RE = re.compile(r"^\s*\(\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\)\s*$")


def stem_asks_intercepts_without_figure(stem: str) -> bool:
    """True when a question asks for axis intercepts without explicitly referring to a given figure."""
    plain = str(stem or "").replace("$", "")
    return bool(_INTERCEPT_ASK_RE.search(plain)) and not bool(_REFERS_TO_FIGURE_RE.search(plain))
_PERP_PAIR_RE = re.compile(r"([A-Z]{2})\s*(?:\\perp|⊥|垂直于?)\s*([A-Z]{2})")
_ANGLE_90_RE = re.compile(r"(?:\\angle|∠)\s*([A-Z]{3})\s*=\s*90")
_PARALLEL_PAIR_RE = re.compile(r"([A-Z]{2})\s*(?://|∥|\\parallel|平行于?)\s*([A-Z]{2})")
_EQUAL_PAIR_RE = re.compile(r"([A-Z]{2})\s*=\s*([A-Z]{2})(?![A-Z0-9])")

_GEOM_KINDS = {"triangle", "quadrilateral", "circle", "solid_geometry"}
_GEOM_POINT_PATTERNS = (
    re.compile(r"(?:点|垂足为?|交于点?|交.{1,5}于)\s*([A-Z])(?![a-z0-9])"),
    re.compile(r"([A-Z])\s*是\s*[A-Z]{2}\s*(?:上|的)?(?:一点|中点|三等分点)"),
    re.compile(r"中点\s*([A-Z])(?![a-z0-9])"),
    re.compile(r"(?:^|[，,；;。：:△∠\s]|求证|证明)([A-Z]{2})\s*(?:⊥|\\perp|∥|\\parallel|=)(?![a-z])"),
    re.compile(r"(?:⊥|\\perp|∥|\\parallel|=)\s*([A-Z]{2})(?![A-Za-z0-9])"),
    re.compile(r"(?:连结|连接|作)\s*([A-Z]{2})(?![A-Za-z0-9])"),
)
_SOLID_DEFAULT_VERTICES = {
    "cube": {"A", "B", "C", "D", "A1", "B1", "C1", "D1"},
    "cuboid": {"A", "B", "C", "D", "A1", "B1", "C1", "D1"},
    "pyramid": {"A", "B", "C", "D", "P", "O"},
    "triangular_prism": {"A", "B", "C", "A1", "B1", "C1"},
}


def check_diagram_completeness(spec, stem: str = "") -> list[str]:
    """Non-blocking check warning when a geometry stem references multiple auxiliary points absent from spec."""
    if not isinstance(spec, dict) or not stem:
        return []
    from backend.subject_diagrams import _normalize_diagram_spec

    norm = _normalize_diagram_spec(spec)
    kind = str(norm.get("kind") or "").strip().lower()
    if kind not in _GEOM_KINDS:
        return []

    declared: set[str] = set()
    if kind == "circle":
        declared.add(str(norm.get("label", "O")).strip() or "O")
        for v in norm.get("vertices") or ():
            if isinstance(v, dict) and v.get("name"):
                declared.add(str(v["name"]).strip())
        diameters = []
        if norm.get("diameter"):
            diameters.append(norm["diameter"])
        diameters.extend(norm.get("diameters") or ())
        for d in diameters:
            edge = d.get("edge") or d.get("name") if isinstance(d, dict) else d
            declared.update(re.findall(r"[A-Z][0-9']?", str(edge or "")))
    elif kind == "solid_geometry":
        shape = str(norm.get("shape", "cube")).strip().lower()
        declared.update(_SOLID_DEFAULT_VERTICES.get(shape, set()))
    else:
        default_labels = ["A", "B", "C"] if kind == "triangle" else ["A", "B", "C", "D"]
        construct = norm.get("construct") if isinstance(norm.get("construct"), dict) else {}
        labels = norm.get("labels") or construct.get("labels") or default_labels
        for lbl in labels:
            declared.add(str(lbl).strip())

    for aux_name in (norm.get("auxiliary_points") or {}):
        declared.add(str(aux_name).strip())
    for item in (norm.get("derived_points") or ()):
        if isinstance(item, dict) and item.get("name"):
            declared.add(str(item["name"]).strip())

    plain_stem = str(stem or "").replace("$", "")
    referenced: set[str] = set()
    for m in re.finditer(r"(?:△|\\triangle|∠|\\angle)\s*([A-Z]{3})", plain_stem):
        referenced.update(m.group(1))
    for pat in _GEOM_POINT_PATTERNS:
        for m in pat.finditer(plain_stem):
            referenced.update(m.group(1))

    missing = sorted(pt for pt in referenced if pt not in declared)
    if len(missing) >= 2:
        return [f"题图可能缺少题干提及的辅助点 {', '.join(missing)}，请检查配图完整性。"]
    return []


def inspect_diagram_image(
    raw: bytes,
    *,
    min_width: int = 100,
    min_height: int = 100,
    max_width: int = 8000,
    max_height: int = 8000,
    min_aspect: float = 0.2,
    max_aspect: float = 5.0,
    min_non_white_ratio: float = 0.002,
    max_non_white_ratio: float = 0.90,
    min_dark_ratio: float = 0.001,
    max_dark_ratio: float = 0.65,
    min_contrast: int = 40,
) -> dict:
    """Validate rendered diagram image integrity, dimensions, aspect ratio, and ink balance."""
    verified = verify_image_bytes(raw)
    with Image.open(BytesIO(verified)) as image:
        gray = image.convert("L")
        width, height = gray.size
        if width < min_width or height < min_height:
            raise ValueError(f"题图尺寸过小（{width}×{height}px），无法清晰印刷。")
        if width > max_width or height > max_height:
            raise ValueError(f"题图尺寸过大（{width}×{height}px）。")
        aspect = width / float(height)
        if not (min_aspect <= aspect <= max_aspect):
            raise ValueError(f"题图宽高比异常（{aspect:.2f}），疑似畸变图。")
        hist = gray.histogram()
        total = float(width * height)
        non_white_ratio = sum(hist[:245]) / total
        dark_ratio = sum(hist[:180]) / total
        lo, hi = gray.getextrema()
        contrast = int(hi - lo)
        if non_white_ratio < min_non_white_ratio or dark_ratio < min_dark_ratio:
            raise ValueError("题图几乎为空白或线条过淡，未通过质量检查。")
        if non_white_ratio > max_non_white_ratio or dark_ratio > max_dark_ratio:
            raise ValueError("题图墨量异常偏高（疑似全黑或损坏渲染），未通过质量检查。")
        if contrast < min_contrast:
            raise ValueError(f"题图对比度不足（{contrast}），未通过质量检查。")
    return {
        "width": width,
        "height": height,
        "aspect_ratio": round(aspect, 3),
        "non_white_ratio": round(non_white_ratio, 4),
        "dark_ratio": round(dark_ratio, 4),
        "contrast": contrast,
    }


def verify_image_bytes(raw: bytes) -> bytes:
    """Verify raw bytes represent a valid, decodable image."""
    if not raw or len(raw) > 20 * 1024 * 1024:
        raise ValueError("题图为空或超过 20 MB。")
    try:
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as image:
            if image.width * image.height > 24_000_000 or getattr(image, "is_animated", False):
                raise ValueError("题图须为 2400 万像素以内的静态图片。")
            image.verify()
        with Image.open(BytesIO(raw)) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("题图损坏，无法读取图片。") from exc
    return raw


def _extract_group_pairs(raw_groups):
    pairs = set()
    for entry in raw_groups or ():
        if isinstance(entry, dict) and entry.get("edge"):
            toks = re.findall(r"[A-Z][0-9']?", str(entry["edge"]))
            if len(toks) == 2:
                pairs.add(tuple(sorted(toks)))
        elif isinstance(entry, (list, tuple)):
            segs = [tuple(sorted(re.findall(r"[A-Z][0-9']?", str(e)))) for e in entry]
            segs = [s for s in segs if len(s) == 2]
            for i in range(len(segs)):
                for j in range(i + 1, len(segs)):
                    pairs.add(tuple(sorted((segs[i], segs[j]))))
    return pairs


def validate_diagram_contract(spec, alt: str = "", *, stem: str = "", answers=None):
    """Reject diagram specs or alt text that leak pending proof targets or answers."""
    if not isinstance(spec, dict):
        return
    plain_stem = str(stem or "").replace("$", "")
    proof_clauses = _PROOF_SPLIT_RE.findall(plain_stem)
    if proof_clauses:
        proof_tail = "；".join(proof_clauses)
        marked_right = set()
        for ang in spec.get("right_angles") or ():
            toks = re.findall(r"[A-Z][0-9']?", str(ang))
            if len(toks) == 3:
                marked_right.add((toks[1], tuple(sorted((toks[0], toks[2])))))
                marked_right.add(toks[1])
        if spec.get("right_angle"):
            marked_right.add(str(spec["right_angle"]).strip())
        for mark in spec.get("angle_labels") or ():
            if isinstance(mark, dict) and str(mark.get("text", "")).strip() in {"90°", "90"}:
                toks = re.findall(r"[A-Z][0-9']?", str(mark.get("angle", "")))
                if len(toks) == 3:
                    marked_right.add((toks[1], tuple(sorted((toks[0], toks[2])))))
                    marked_right.add(toks[1])
        for m in _ANGLE_90_RE.finditer(proof_tail):
            ang = m.group(1)
            key = (ang[1], tuple(sorted((ang[0], ang[2]))))
            if key in marked_right or ang[1] in marked_right:
                raise ValueError(f"题图不得提前标出待证直角 ∠{ang}=90°。")
        for m in _PERP_PAIR_RE.finditer(proof_tail):
            s1, s2 = m.group(1), m.group(2)
            shared = set(s1) & set(s2)
            if len(shared) == 1:
                v = next(iter(shared))
                other = tuple(sorted([c for c in s1 + s2 if c != v]))
                if len(other) == 2 and ((v, other) in marked_right or v in marked_right):
                    raise ValueError(f"题图不得提前标出待证垂直 {s1}⊥{s2}。")

        marked_parallel = _extract_group_pairs(spec.get("parallel_segments"))
        for m in _PARALLEL_PAIR_RE.finditer(proof_tail):
            pair = tuple(sorted((tuple(sorted(m.group(1))), tuple(sorted(m.group(2))))))
            if pair in marked_parallel:
                raise ValueError(f"题图不得提前标出待证平行 {m.group(1)}∥{m.group(2)}。")

        marked_equal = _extract_group_pairs(spec.get("equal_segments"))
        for m in _EQUAL_PAIR_RE.finditer(proof_tail):
            pair = tuple(sorted((tuple(sorted(m.group(1))), tuple(sorted(m.group(2))))))
            if pair in marked_equal:
                raise ValueError(f"题图不得提前标出待证等长 {m.group(1)}={m.group(2)}。")

    if answers:
        norm_stem = re.sub(r"\s+", "", plain_stem)
        ans_values = set()
        for ans in answers:
            cleaned = re.sub(r"[\s$]+", "", str(ans or ""))
            if cleaned and not re.fullmatch(r"[A-H]", cleaned):
                ans_values.add(cleaned)
        if ans_values:
            raw_edges = spec.get("edge_labels") or ()
            items = (
                [{"text": v} for v in raw_edges.values()]
                if isinstance(raw_edges, dict)
                else raw_edges
            )
            for mark in items:
                if isinstance(mark, dict):
                    raw_val = mark.get("text", mark.get("label", ""))
                    txt = re.sub(r"[\s$]+", "", str(raw_val))
                    if txt in ans_values and txt not in norm_stem:
                        raise ValueError(f"题图标注 {raw_val} 泄露了待求答案。")
            ans_angle_vals = {re.sub(r"°$", "", v) for v in ans_values}
            norm_stem_deg = re.sub(r"°", "", norm_stem)
            raw_angles = spec.get("angle_labels") or ()
            ang_items = (
                [{"text": v} for v in raw_angles.values()]
                if isinstance(raw_angles, dict)
                else raw_angles
            )
            for mark in ang_items:
                if isinstance(mark, dict):
                    raw_val = mark.get("text", mark.get("label", ""))
                    txt = re.sub(r"[\s$°]+", "", str(raw_val))
                    if txt and txt in ans_angle_vals and txt not in norm_stem_deg:
                        raise ValueError(f"题图角度标注 {raw_val} 泄露了待求答案。")


def _enforce_given_right_triangle(cleaned: dict, plain_stem: str, forbidden_right_verts: set[str]) -> None:
    """When a triangle stem gives a right angle (not to be proved), ensure orthogonal geometry and a right-angle mark."""
    import math

    if str(cleaned.get("kind") or "").strip().lower() != "triangle":
        return
    # Strip proof/inquiry clauses so we only inspect given conditions.
    premise = _PROOF_SPLIT_RE.sub("", plain_stem)
    right_v = None
    m_single = re.search(r"(?:\\angle|∠)\s*([A-Z])\s*=\s*90(?!\d)", premise)
    if m_single:
        right_v = m_single.group(1)
    else:
        m_triple = re.search(r"(?:\\angle|∠)\s*([A-Z]{3})\s*=\s*90(?!\d)", premise)
        if m_triple:
            right_v = m_triple.group(1)[1]
        else:
            m_zh = re.search(r"直角在\s*([A-Z])(?![a-z0-9])", premise)
            if m_zh:
                right_v = m_zh.group(1)
    if not right_v or right_v in forbidden_right_verts:
        return

    construct = cleaned.get("construct") if isinstance(cleaned.get("construct"), dict) else None
    labels = [str(x).strip() for x in (cleaned.get("labels") or (construct.get("labels") if construct else None) or ["A", "B", "C"])]
    if len(labels) != 3 or right_v not in labels:
        return

    other_vs = [v for v in labels if v != right_v]
    pts = cleaned.get("points")
    if isinstance(pts, list) and len(pts) == 3 and not cleaned.get("auxiliary_points"):
        try:
            coords = {lbl: (float(p[0]), float(p[1])) for lbl, p in zip(labels, pts)}
            vx, vy = coords[right_v]
            u = (coords[other_vs[0]][0] - vx, coords[other_vs[0]][1] - vy)
            w = (coords[other_vs[1]][0] - vx, coords[other_vs[1]][1] - vy)
            lu = math.hypot(*u)
            lw = math.hypot(*w)
            if lu > 1e-6 and lw > 1e-6:
                cos_val = max(-1.0, min(1.0, (u[0] * w[0] + u[1] * w[1]) / (lu * lw)))
                ang_deg = math.degrees(math.acos(cos_val))
                if abs(ang_deg - 90.0) > 2.0:
                    # Recover explicit leg lengths from premise if present, else keep existing lengths.
                    def _leg_len(v1: str, v2: str, fallback: float) -> float:
                        m = re.search(rf"(?<![A-Za-z])(?:{v1}{v2}|{v2}{v1})\s*=\s*(\d+(?:\.\d+)?)(?![\d./^])", premise)
                        if m:
                            val = float(m.group(1))
                            if 0 < val <= 1000:
                                return val
                        return fallback

                    a = _leg_len(right_v, other_vs[0], lu)
                    b = _leg_len(right_v, other_vs[1], lw)
                    mapping = {right_v: [0.0, 0.0], other_vs[0]: [a, 0.0], other_vs[1]: [0.0, b]}
                    cleaned["points"] = [mapping[lbl] for lbl in labels]
        except (TypeError, ValueError, IndexError):
            pass

    existing_right = str(cleaned.get("right_angle") or "").strip()
    existing_list = cleaned.get("right_angles") or []
    already_marked = existing_right == right_v or any(
        len(toks) == 3 and toks[1] == right_v
        for ang in existing_list
        for toks in [re.findall(r"[A-Z][0-9']?", str(ang))]
    )
    if not already_marked:
        cleaned["right_angle"] = right_v


def sanitize_diagram_contract(spec, *, stem: str = "", answers=None):
    """Return a cleaned copy of spec with pending-proof or answer-leaking marks stripped."""
    if not isinstance(spec, dict):
        return spec
    cleaned = dict(spec)
    plain_stem = str(stem or "").replace("$", "")
    forbidden_right_verts: set[str] = set()
    proof_clauses = _PROOF_SPLIT_RE.findall(plain_stem)
    if proof_clauses:
        proof_tail = "；".join(proof_clauses)
        forbidden_right_keys = set()
        for m in _ANGLE_90_RE.finditer(proof_tail):
            ang = m.group(1)
            forbidden_right_keys.add((ang[1], tuple(sorted((ang[0], ang[2])))))
            forbidden_right_verts.add(ang[1])
        for m in _PERP_PAIR_RE.finditer(proof_tail):
            s1, s2 = m.group(1), m.group(2)
            shared = set(s1) & set(s2)
            if len(shared) == 1:
                v = next(iter(shared))
                other = tuple(sorted([c for c in s1 + s2 if c != v]))
                if len(other) == 2:
                    forbidden_right_keys.add((v, other))
                    forbidden_right_verts.add(v)
        if forbidden_right_keys or forbidden_right_verts:
            if cleaned.get("right_angles"):
                kept = []
                for ang in cleaned["right_angles"]:
                    toks = re.findall(r"[A-Z][0-9']?", str(ang))
                    if len(toks) == 3 and (
                        (toks[1], tuple(sorted((toks[0], toks[2])))) in forbidden_right_keys
                        or toks[1] in forbidden_right_verts
                    ):
                        continue
                    kept.append(ang)
                cleaned["right_angles"] = kept
            if cleaned.get("right_angle") and str(cleaned["right_angle"]).strip() in forbidden_right_verts:
                cleaned.pop("right_angle", None)
            if cleaned.get("angle_labels"):
                kept = []
                for mark in cleaned["angle_labels"]:
                    if isinstance(mark, dict) and str(mark.get("text", "")).strip() in {"90°", "90"}:
                        toks = re.findall(r"[A-Z][0-9']?", str(mark.get("angle", "")))
                        if len(toks) == 3 and (
                            (toks[1], tuple(sorted((toks[0], toks[2])))) in forbidden_right_keys
                            or toks[1] in forbidden_right_verts
                        ):
                            continue
                    kept.append(mark)
                cleaned["angle_labels"] = kept

        forbidden_para = {
            tuple(sorted((tuple(sorted(m.group(1))), tuple(sorted(m.group(2))))))
            for m in _PARALLEL_PAIR_RE.finditer(proof_tail)
        }
        if forbidden_para and cleaned.get("parallel_segments"):
            cleaned["parallel_segments"] = [
                grp for grp in cleaned["parallel_segments"] if not (_extract_group_pairs([grp]) & forbidden_para)
            ]

        forbidden_eq = {
            tuple(sorted((tuple(sorted(m.group(1))), tuple(sorted(m.group(2))))))
            for m in _EQUAL_PAIR_RE.finditer(proof_tail)
        }
        if forbidden_eq and cleaned.get("equal_segments"):
            cleaned["equal_segments"] = [
                grp for grp in cleaned["equal_segments"] if not (_extract_group_pairs([grp]) & forbidden_eq)
            ]

    if answers and (cleaned.get("edge_labels") or cleaned.get("angle_labels")):
        norm_stem = re.sub(r"\s+", "", plain_stem)
        ans_values = set()
        for ans in answers:
            val = re.sub(r"[\s$]+", "", str(ans or ""))
            if val and not re.fullmatch(r"[A-H]", val):
                ans_values.add(val)
        if ans_values:
            if cleaned.get("edge_labels"):
                raw_edges = cleaned["edge_labels"]
                if isinstance(raw_edges, dict):
                    cleaned["edge_labels"] = {
                        k: v
                        for k, v in raw_edges.items()
                        if not (re.sub(r"[\s$]+", "", str(v)) in ans_values and re.sub(r"[\s$]+", "", str(v)) not in norm_stem)
                    }
                elif isinstance(raw_edges, list):
                    cleaned["edge_labels"] = [
                        m
                        for m in raw_edges
                        if not (
                            isinstance(m, dict)
                            and re.sub(r"[\s$]+", "", str(m.get("text", m.get("label", "")))) in ans_values
                            and re.sub(r"[\s$]+", "", str(m.get("text", m.get("label", "")))) not in norm_stem
                        )
                    ]
            if cleaned.get("angle_labels"):
                ans_angle_vals = {re.sub(r"°$", "", v) for v in ans_values}
                norm_stem_deg = re.sub(r"°", "", norm_stem)
                raw_angles = cleaned["angle_labels"]
                if isinstance(raw_angles, dict):
                    cleaned["angle_labels"] = {
                        k: v
                        for k, v in raw_angles.items()
                        if not (
                            re.sub(r"[\s$°]+", "", str(v)) in ans_angle_vals
                            and re.sub(r"[\s$°]+", "", str(v)) not in norm_stem_deg
                        )
                    }
                elif isinstance(raw_angles, list):
                    cleaned["angle_labels"] = [
                        m
                        for m in raw_angles
                        if not (
                            isinstance(m, dict)
                            and re.sub(r"[\s$°]+", "", str(m.get("text", m.get("label", "")))) in ans_angle_vals
                            and re.sub(r"[\s$°]+", "", str(m.get("text", m.get("label", "")))) not in norm_stem_deg
                        )
                    ]
    kind = str(cleaned.get("kind") or "").strip().lower()
    if kind == "triangle" and plain_stem:
        _enforce_given_right_triangle(cleaned, plain_stem, forbidden_right_verts)
    if kind == "function" and (stem_asks_intercepts_without_figure(stem) or bool(_INTERCEPT_ASK_RE.search(plain_stem))):
        cleaned["hide_ticks"] = True
        cleaned["grid"] = False
        cleaned["mark_intercepts"] = False
        cleaned["show_equation"] = False
        cleaned["equal_aspect"] = True
        cleaned.pop("equation_label", None)
        cleaned.pop("label", None)
        raw_pts = cleaned.get("points")
        if isinstance(raw_pts, list) and raw_pts:
            letters = iter("ABCDEFGH")
            relabeled = []
            for pt in raw_pts:
                if isinstance(pt, dict) and "x" in pt and "y" in pt:
                    new_pt = dict(pt)
                    lbl = str(new_pt.get("label") or "")
                    if not lbl or _COORD_LABEL_RE.match(lbl):
                        try:
                            new_pt["label"] = next(letters)
                        except StopIteration:
                            new_pt["label"] = ""
                    relabeled.append(new_pt)
            cleaned["points"] = relabeled
    return cleaned


def _infer_default_forces(spec: dict, *, stem: str = "", answers=None) -> list[dict]:
    """Build physically accurate fallback forces when a force_diagram omits/empties `forces`."""
    from backend.subject_diagrams import _coerce_angle_deg

    scene = str(spec.get("scene", "incline")).strip().lower()
    ang, _ = _coerce_angle_deg(spec.get("angle", 30), base_ang=30.0, default=30.0)
    if not (0 < ang < 85):
        ang = 30.0
    ans_text = " ".join(str(a or "") for a in (answers or ()))
    combined = f"{stem}\n{ans_text}"
    smooth = ("光滑" in combined or "无摩擦" in combined or "不计摩擦" in combined) and not re.search(r"粗糙|摩擦力|动摩擦|静摩擦", combined)
    if scene == "incline":
        forces = [{"label": "G", "angle": -90}, {"label": "N", "angle": 90 + ang}]
        if not smooth:
            fdir = str(spec.get("friction_direction") or "").strip().lower()
            motion = str(spec.get("motion") or "").strip().lower()
            if fdir in {"down", "downslope", "沿斜面向下", "向下"} or motion in {"up", "sliding_up", "上滑"} or re.search(r"沿斜面向上滑动|上滑|沿斜面向下摩擦", combined):
                f_ang = ang - 180.0
            else:
                f_ang = ang
            forces.append({"label": "f", "angle": f_ang})
        return forces
    forces = [{"label": "G", "angle": -90}, {"label": "N", "angle": 90}]
    if not smooth:
        forces.append({"label": "f", "angle": 180})
    return forces


_CONCRETE_DEGREE_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:°|度|\\circ|\\degree)")


def _stem_uses_abstract_theta(stem: str) -> bool:
    plain = str(stem or "")
    return bool(re.search(r"θ|\\theta", plain)) and not bool(_CONCRETE_DEGREE_RE.search(plain))


def build_split_diagram_specs(spec, *, stem: str = "", answers=None):
    """Return (student_spec, teacher_spec, notes) enforcing student/teacher diagram split.

    - force_diagram: student gets base scene (no force arrows), teacher gets full force-vector diagram
      (auto-synthesizing standard G/N/f vectors if `forces` is omitted/empty so teacher is NEVER 0-arrow).
    - function asking for intercepts without '如图': student gets None (no leak), teacher gets full diagram.
    - all other kinds: student gets sanitized spec, teacher reuses it (teacher_spec=None).
    """
    if not isinstance(spec, dict):
        return spec, None, []
    notes: list[str] = []
    sanitized = sanitize_diagram_contract(spec, stem=stem, answers=answers)
    if sanitized != spec:
        notes.append("题图已自动移除可能泄题的待证结论或答案标注。")
    kind = str(spec.get("kind") or "").strip().lower()
    if kind == "force_diagram":
        student_spec = dict(sanitized)
        student_spec["show_forces"] = False
        student_spec.pop("forces", None)
        teacher_spec = dict(spec)
        teacher_spec["show_forces"] = True
        raw_ang_val = spec.get("angle")
        ang_is_symbolic = isinstance(raw_ang_val, str) and bool(re.search(r"θ|\\theta|theta", raw_ang_val, re.I))
        if (_stem_uses_abstract_theta(stem) or ang_is_symbolic) and not spec.get("angle_label"):
            student_spec["angle_label"] = "θ"
            teacher_spec["angle_label"] = "θ"
        raw_forces = teacher_spec.get("forces")
        if not isinstance(raw_forces, list) or len(raw_forces) == 0:
            teacher_spec["forces"] = _infer_default_forces(teacher_spec, stem=stem, answers=answers)
            notes.append("受力图未填写 forces，教师解析图已自动补全标准受力箭头（G/N/f）。")
        return student_spec, teacher_spec, notes
    if kind == "function" and stem_asks_intercepts_without_figure(stem):
        teacher_spec = dict(spec)
        teacher_spec["hide_ticks"] = False
        teacher_spec["equal_aspect"] = True
        if teacher_spec.get("mark_intercepts") is None:
            teacher_spec["mark_intercepts"] = True
        notes.append("函数题要求求坐标轴交点且未写“如图”，学生卷已隐藏防泄答，完整解析图仅嵌入教师卷。")
        return None, teacher_spec, notes
    return sanitized, None, notes


def render_diagram(spec: dict, *, alt: str = "题图", stem: str = "", answers=None, sanitize: bool = False) -> bytes:
    """Validate/sanitize a declarative diagram spec and render verified PNG bytes."""
    if not isinstance(spec, dict):
        raise ValueError("题图声明必须是 JSON 对象。")
    spec_to_use = sanitize_diagram_contract(spec, stem=stem, answers=answers) if sanitize else spec
    validate_diagram_contract(spec_to_use, alt, stem=stem, answers=answers)
    try:
        raw = render_subject_diagram(spec_to_use)
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, OSError) as exc:
        raise ValueError(f"题图绘制失败：{exc}") from exc
    inspect_diagram_image(raw)
    return raw


def passage_payload(first: dict | None) -> dict:
    if first and (first.get("passage_id") or first.get("passage_payload")):
        return first.get("passage_payload") or {}
    return {}
