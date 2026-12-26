"""Variants for diagrams."""
from __future__ import annotations

import re
from backend.figures.normalize import _normalize_diagram_spec
from backend.figures.contracts import sanitize_diagram_contract, stem_asks_intercepts_without_figure


def _infer_default_forces(spec: dict, *, stem: str = "", answers=None) -> list[dict]:
    """Build physically accurate fallback forces when a force_diagram omits/empties `forces`."""
    from backend.figures.numbers import _coerce_angle_deg

    scene = str(spec.get("scene", "incline")).strip().lower()
    ang, _ = _coerce_angle_deg(spec.get("angle", 30), base_ang=30.0, default=30.0)
    if not (0 < ang < 85):
        ang = 30.0
    ans_text = " ".join(str(a or "") for a in (answers or ()))
    combined = f"{stem}\n{ans_text}"
    smooth = re.search(r"光滑|无摩擦|不计摩擦", combined)
    forces = [{"label": "G", "angle": -90}, {"label": "N", "angle": 90}]
    balanced = ("静止" in stem and "粗糙" in stem and
                re.search(r"(?:三|3)个?力", ans_text) and
                all(re.search(pattern, ans_text) for pattern in
                    (r"\bG\b|重力", r"\bN\b|支持力", r"\bf\b|摩擦力")))
    if scene == "incline":
        forces[1]["angle"] += ang
        direction = str(spec.get("friction_direction", "")).lower()
        motion = spec.get("motion")
        if smooth:
            return forces
        if direction in {"down", "downslope", "沿斜面向下", "向下"}:
            forces.append({"label": "f", "angle": ang-180})
        elif direction in {"up", "upslope", "沿斜面向上", "向上"}:
            forces.append({"label": "f", "angle": ang})
        elif motion in ("sliding_up", "上滑") or "沿斜面向上滑动" in stem:
            forces.append({"label": "f", "angle": ang-180})
        elif motion in ("sliding_down", "下滑") or "沿斜面向下滑动" in stem:
            forces.append({"label": "f", "angle": ang})
        elif balanced:
            # Equilibrium with exactly gravity, normal and friction fixes the direction.
            forces.append({"label": "f", "angle": ang})
    elif not smooth and spec.get("friction_direction"):
        forces.append({"label": "f"})
    return forces


_CONCRETE_DEGREE_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:°|度|\\circ|\\degree)")


def _stem_uses_abstract_theta(stem: str) -> bool:
    plain = str(stem or "")
    return bool(re.search(r"θ|\\theta", plain)) and not bool(_CONCRETE_DEGREE_RE.search(plain))


def build_split_diagram_specs(spec, *, stem: str = "", answers=None):
    """Return (student_spec, teacher_spec, notes) enforcing student/teacher diagram split.

    - force_diagram: student sees explicitly given vectors only, teacher gets full force-vector diagram
      (auto-synthesizing standard G/N/f vectors if `forces` is omitted/empty so teacher is NEVER 0-arrow).
    - function asking for intercepts without '如图': student gets None (no leak), teacher gets full diagram.
    - all other kinds: student gets sanitized spec, teacher reuses it (teacher_spec=None).
    """
    if not isinstance(spec, dict):
        return spec, None, []
    notes: list[str] = []
    spec = _normalize_diagram_spec(spec)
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
            notes.append("已自动补全受力箭头，请核对已知条件。方向无法确定时不补摩擦力。")
        # Never promote inferred answer vectors into the student diagram.
        known = []
        for force in raw_forces if isinstance(raw_forces, list) else []:
            if not isinstance(force, dict):
                continue
            label = str(force.get("label") or "").strip()
            if not label:
                continue
            token = rf"(?<![A-Za-z]){re.escape(label)}(?![A-Za-z])"
            legend = rf"图中[^。！？\n]*?{token}\s*(?:表示|代表|为已知)"
            given = rf"(?:已给出|已画出|已标出|已知)\s*(?:拉力|重力|支持力|摩擦力)?\s*{token}"
            if re.search(legend, stem) or re.search(given, stem):
                known.append(force)
        if known:
            student_spec.update(show_forces=True, forces=known, mode="full")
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
