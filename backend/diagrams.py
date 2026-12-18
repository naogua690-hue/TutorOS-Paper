"""Declarative diagram contract validation, sanitization, and local asset rendering."""
from io import BytesIO
import re

from PIL import Image

from backend.subject_diagrams import render as render_subject_diagram


_PROOF_SPLIT_RE = re.compile(r"(?:求证|证明|试说明|判断|探究)[^。！？\n]*")
_PERP_PAIR_RE = re.compile(r"([A-Z]{2})\s*(?:\\perp|⊥|垂直于?)\s*([A-Z]{2})")
_ANGLE_90_RE = re.compile(r"(?:\\angle|∠)\s*([A-Z]{3})\s*=\s*90")
_PARALLEL_PAIR_RE = re.compile(r"([A-Z]{2})\s*(?://|∥|\\parallel|平行于?)\s*([A-Z]{2})")
_EQUAL_PAIR_RE = re.compile(r"([A-Z]{2})\s*=\s*([A-Z]{2})(?![A-Z0-9])")


def verify_image_bytes(raw: bytes) -> bytes:
    """Verify raw bytes represent a valid, decodable image."""
    if not raw:
        raise ValueError("题图内容为空。")
    try:
        with Image.open(BytesIO(raw)) as image:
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


def sanitize_diagram_contract(spec, *, stem: str = "", answers=None):
    """Return a cleaned copy of spec with pending-proof or answer-leaking marks stripped."""
    if not isinstance(spec, dict):
        return spec
    cleaned = dict(spec)
    plain_stem = str(stem or "").replace("$", "")
    proof_clauses = _PROOF_SPLIT_RE.findall(plain_stem)
    if proof_clauses:
        proof_tail = "；".join(proof_clauses)
        forbidden_right_keys = set()
        forbidden_right_verts = set()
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

    if answers and cleaned.get("edge_labels"):
        norm_stem = re.sub(r"\s+", "", plain_stem)
        ans_values = set()
        for ans in answers:
            val = re.sub(r"[\s$]+", "", str(ans or ""))
            if val and not re.fullmatch(r"[A-H]", val):
                ans_values.add(val)
        if ans_values:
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
    return cleaned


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
    return verify_image_bytes(raw)


def passage_payload(first: dict | None) -> dict:
    if first and (first.get("passage_id") or first.get("passage_payload")):
        return first.get("passage_payload") or {}
    return {}
