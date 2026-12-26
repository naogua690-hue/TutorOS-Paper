"""Variants for diagrams."""
from __future__ import annotations

import re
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
