"""Normalize for subject diagrams."""
from __future__ import annotations




_QUAD_KIND_ALIASES = {"parallelogram", "rectangle", "square", "rhombus", "trapezoid", "polygon"}
_TRI_KIND_ALIASES = {"right_triangle", "isosceles_triangle", "equilateral_triangle", "sas_triangle", "sss_triangle"}
_DERIVED_KIND_ALIASES = {
    "mid": "midpoint",
    "perp": "perpendicular",
    "intersect": "intersection",
    "projection": "foot",
    "perp_foot": "foot",
    "foot_of_perpendicular": "foot",
    "reflection": "reflect",
    "symmetry": "reflect",
    "point_on_segment": "ratio",
    "divide": "ratio",
    "section": "ratio",
}


def _normalize_derived_point(item, fallback_name=""):
    entry = dict(item)
    raw_kind = str(
        entry.get("kind") or entry.get("type") or entry.get("op") or entry.get("method") or entry.get("mode") or ""
    ).strip().lower()
    dkind = _DERIVED_KIND_ALIASES.get(raw_kind, raw_kind)
    if dkind:
        entry["kind"] = dkind
    if not str(entry.get("name", "")).strip():
        for key in (("label", "id", "vertex") if dkind == "reflect" else ("label", "id", "vertex", "point")):
            val = str(entry.get(key, "")).strip()
            if val:
                entry["name"] = val
                break
        if not str(entry.get("name", "")).strip() and fallback_name:
            entry["name"] = str(fallback_name).strip()

    if dkind in ("midpoint", "ratio"):
        if "of" not in entry and "between" not in entry:
            for alt in ("segment", "edge", "on", "line", "points"):
                if alt in entry:
                    entry["of"] = entry[alt]
                    break
        if dkind == "ratio" and "ratios" not in entry and "ratio" not in entry:
            for alt in ("t", "fraction", "pos"):
                if alt in entry:
                    entry["ratio"] = entry[alt]
                    break
    elif dkind == "foot":
        if "from" not in entry:
            for alt in ("point", "vertex"):
                if alt in entry:
                    entry["from"] = entry[alt]
                    break
        if "to" not in entry:
            for alt in ("on", "line", "segment", "edge"):
                if alt in entry:
                    entry["to"] = entry[alt]
                    break
    elif dkind == "parallel":
        if "from" not in entry:
            for alt in ("point", "vertex"):
                if alt in entry:
                    entry["from"] = entry[alt]
                    break
        if "along" not in entry:
            for alt in ("to", "line", "segment", "edge", "parallel_to"):
                if alt in entry:
                    entry["along"] = entry[alt]
                    break
    elif dkind == "perpendicular":
        if "from" not in entry:
            for alt in ("point", "vertex"):
                if alt in entry:
                    entry["from"] = entry[alt]
                    break
        if "to" not in entry:
            for alt in ("on", "line", "segment", "edge"):
                if alt in entry:
                    entry["to"] = entry[alt]
                    break
        if "length" not in entry:
            entry["length"] = 2.0
    elif dkind == "intersection":
        if "lines" not in entry:
            for alt in ("of", "segments", "edges"):
                if alt in entry:
                    entry["lines"] = entry[alt]
                    break
            else:
                if "line1" in entry and "line2" in entry:
                    entry["lines"] = [entry["line1"], entry["line2"]]
                elif "seg1" in entry and "seg2" in entry:
                    entry["lines"] = [entry["seg1"], entry["seg2"]]
    elif dkind == "reflect":
        if "point" not in entry and "from" in entry:
            entry["point"] = entry["from"]
        if "across" not in entry:
            for alt in ("line", "axis", "over", "segment", "edge"):
                if alt in entry:
                    entry["across"] = entry[alt]
                    break
    return entry


def _normalize_diagram_spec(raw):
    """Tolerate common LLM schema variations so valid geometry/diagram ideas render cleanly."""
    spec = dict(raw)
    kind = str(spec.get("kind") or spec.get("type") or "").strip().lower()
    if kind in _QUAD_KIND_ALIASES:
        construct = dict(spec.get("construct") or {})
        if not construct.get("type") and not construct.get("shape"):
            construct["type"] = "parallelogram" if kind == "polygon" else kind
        spec["kind"] = "quadrilateral"
        if not spec.get("points"):
            spec["construct"] = construct
    elif kind in _TRI_KIND_ALIASES:
        construct = dict(spec.get("construct") or {})
        if not construct.get("type") and not construct.get("shape"):
            construct["type"] = kind
        spec["kind"] = "triangle"
        if not spec.get("points"):
            spec["construct"] = construct
    elif kind:
        spec["kind"] = kind

    raw_derived = spec.get("derived_points")
    if isinstance(raw_derived, dict):
        spec["derived_points"] = [
            _normalize_derived_point(v, fallback_name=k) for k, v in raw_derived.items() if isinstance(v, dict)
        ]
    elif isinstance(raw_derived, list):
        spec["derived_points"] = [
            _normalize_derived_point(item) if isinstance(item, dict) else item for item in raw_derived
        ]

    raw_edges = spec.get("edge_labels")
    if isinstance(raw_edges, dict):
        spec["edge_labels"] = [{"edge": str(k), "text": str(v)} for k, v in raw_edges.items()]
    elif isinstance(raw_edges, list):
        norm_edges = []
        for item in raw_edges:
            if isinstance(item, dict):
                entry = dict(item)
                if "text" not in entry and "label" in entry:
                    entry["text"] = entry["label"]
                norm_edges.append(entry)
        spec["edge_labels"] = norm_edges

    raw_angles = spec.get("angle_labels")
    if isinstance(raw_angles, dict):
        spec["angle_labels"] = [{"angle": str(k), "text": str(v)} for k, v in raw_angles.items()]
    elif isinstance(raw_angles, list):
        norm_angles = []
        for item in raw_angles:
            if isinstance(item, dict):
                entry = dict(item)
                if "text" not in entry and "label" in entry:
                    entry["text"] = entry["label"]
                norm_angles.append(entry)
        spec["angle_labels"] = norm_angles
    return spec
