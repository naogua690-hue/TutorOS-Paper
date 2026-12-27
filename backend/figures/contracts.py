"""Contracts for diagrams."""
from __future__ import annotations

import re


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
    from backend.figures.normalize import _normalize_diagram_spec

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
