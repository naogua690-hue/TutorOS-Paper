"""Physics for subject diagrams."""
from __future__ import annotations

import math
import re
from backend.figures.canvas import Drawing
from backend.figures.numbers import _coerce_angle_deg


def _classify_force_role(label: str) -> str | None:
    s = re.sub(r"[\s${}_]+", "", str(label or "")).lower()
    if s in {"g", "mg", "w", "gravity", "重力", "g1", "g2"}:
        return "gravity"
    if s in {"n", "fn", "f支", "n支", "支持力", "弹力"}:
        return "normal"
    if s in {"f", "ff", "f摩", "f静", "f滑", "fs", "fk", "μn", "摩擦力", "静摩擦力", "滑动摩擦力"}:
        return "friction"
    return None


def resolve_incline_force_angle(label: str, incline_deg: float, raw_angle: float | None = None, *, friction_dir: str = "") -> float:
    """Resolve canonical force vector angle (deg, math CCW from +x) on a left-to-right incline rising at incline_deg."""
    role = _classify_force_role(label)
    if role == "gravity":
        return -90.0
    if role == "normal":
        return 90.0 + incline_deg
    if role == "friction":
        fdir = str(friction_dir or "").strip().lower()
        if fdir in {"down", "downslope", "沿斜面向下", "向下"}:
            return incline_deg - 180.0
        if fdir in {"up", "upslope", "沿斜面向上", "向上"}:
            return incline_deg
        if raw_angle is None:
            raise ValueError("请先明确摩擦方向。")
        norm = ((raw_angle + 180.0) % 360.0) - 180.0
        down_target = ((incline_deg - 180.0 + 180.0) % 360.0) - 180.0
        diff_down = abs(((norm - down_target + 180.0) % 360.0) - 180.0)
        if diff_down <= 25.0:
            return incline_deg - 180.0
        return incline_deg
    return -90.0 if raw_angle is None else float(raw_angle)


def draw_physics(spec: dict, surface: Drawing) -> None:
    draw = surface.draw
    font = surface.font
    small_font = surface.small_font
    title_font = surface.title_font
    label = surface.label
    place_free = surface.place_free
    line = surface.line
    scene = str(spec.get("scene", "incline")).strip().lower()
    show_forces = bool(spec.get("show_forces", True)) and str(spec.get("mode", "")).strip().lower() != "base"
    friction_dir = str(spec.get("friction_direction") or spec.get("motion_friction") or "").strip().lower()
    if friction_dir:
        choices = ({"down", "downslope", "沿斜面向下", "向下", "up", "upslope", "沿斜面向上", "向上"}
                   if scene == "incline" else {"left", "right", "向左", "向右"})
        if friction_dir not in choices:
            raise ValueError("请提供与接触面匹配的摩擦方向。")
    if not friction_dir and scene == "incline":
        motion = str(spec.get("motion") or "").strip().lower()
        if motion in {"up", "sliding_up", "上滑"}:
            friction_dir = "down"
        elif motion in {"down", "sliding_down", "下滑"}:
            friction_dir = "up"
    cx, cy = 750.0, 450.0
    contact_x, contact_y = 750.0, 510.0
    actual_ang = 0.0
    if scene == "incline":
        ang, ang_is_sym = _coerce_angle_deg(spec.get("angle", 30), base_ang=30.0, default=math.nan)
        if abs(ang) < 1e-6:
            scene = "ground"
    if scene == "incline":
        ang, ang_is_sym = _coerce_angle_deg(spec.get("angle", 30), base_ang=30.0, default=math.nan)
        if not (0 < ang < 85):
            raise ValueError("斜面角度须在 0 到 85 度之间。")
        rad = math.radians(ang)
        run = min(860, 560 / math.tan(rad))
        base_l, base_r = (750-run/2, 720), (750+run/2, 720)
        apex = (base_r[0], 720-run*math.tan(rad))
        line((base_l, base_r, apex, base_l), 5)
        actual_ang = math.degrees(math.atan2(base_l[1] - apex[1], apex[0] - base_l[0]))
        actual_rad = math.radians(actual_ang)
        if ("angle" in spec or spec.get("angle_label")) and 0 < ang < 85:
            arc_r = 96.0
            draw.arc(
                (base_l[0] - arc_r, base_l[1] - arc_r, base_l[0] + arc_r, base_l[1] + arc_r),
                start=-actual_ang,
                end=0,
                fill=0,
                width=3,
            )
            bis_rad = math.radians(actual_ang * 0.5)
            lx = base_l[0] + (arc_r + 54) * math.cos(bis_rad)
            ly = base_l[1] - (arc_r + 54) * math.sin(bis_rad)
            ang_label_override = str(spec.get("angle_label") or "").strip()
            ang_text = ang_label_override if ang_label_override else ("θ" if (spec.get("abstract_angle") or ang_is_sym) else f"θ={ang:g}°")
            place_free(
                [((lx, ly), "mm"), ((lx + 18, ly - 10), "lm"), ((base_l[0] + 150, base_l[1] - 34), "lm")],
                ang_text,
                face=small_font,
                halo=True,
                fallback=True,
            )
        ux, uy = math.cos(actual_rad), -math.sin(actual_rad)
        nx, ny = -math.sin(actual_rad), -math.cos(actual_rad)
        mid_x, mid_y = (base_l[0] + apex[0]) * 0.5, (base_l[1] + apex[1]) * 0.5
        bw, bh = 110.0, 66.0
        b_pts = [
            (mid_x - ux * bw / 2, mid_y - uy * bw / 2),
            (mid_x + ux * bw / 2, mid_y + uy * bw / 2),
            (mid_x + ux * bw / 2 + nx * bh, mid_y + uy * bw / 2 + ny * bh),
            (mid_x - ux * bw / 2 + nx * bh, mid_y - uy * bw / 2 + ny * bh),
        ]
        draw.polygon(b_pts, fill=240, outline=0, width=4)
        cx, cy = mid_x + nx * bh / 2, mid_y + ny * bh / 2
        contact_x, contact_y = mid_x, mid_y
    else:
        draw.rectangle((660, 390, 840, 510), fill=240, outline=0, width=5)
        line(((280, 510), (1220, 510)), 5)
    if show_forces:
        draw.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=0)
        forces_list = spec.get("forces")
        if not isinstance(forces_list, list) or len(forces_list) == 0:
            if scene == "incline":
                forces_list = [
                    {"label": "G", "angle": -90},
                    {"label": "N", "angle": 90 + actual_ang},
                    *([{"label": "f"}] if friction_dir else []),
                ]
            else:
                forces_list = [{"label": "G", "angle": -90}, {"label": "N", "angle": 90}]
                if friction_dir:
                    forces_list.append({"label": "f"})
        for force in forces_list:
            f_label = str(force.get("label", "F"))[:12]
            role = _classify_force_role(f_label)
            raw_ang = None
            if force.get("angle") is not None:
                fallback_ang = -90.0 if role == "gravity" else (90.0 + actual_ang if (role == "normal" and scene == "incline") else (actual_ang if (role == "friction" and scene == "incline") else -90.0))
                raw_ang, _ = _coerce_angle_deg(force.get("angle"), base_ang=actual_ang if scene == "incline" else 30.0, default=math.nan if role == "friction" else fallback_ang)
            if role == "friction" and scene != "incline" and friction_dir:
                raw_ang = 180.0 if friction_dir in {"left", "向左"} else 0.0
            if role == "friction" and not friction_dir:
                if raw_ang is None or not math.isfinite(raw_ang) or abs(math.sin(math.radians(raw_ang-actual_ang))) > 0.001:
                    raise ValueError("请明确摩擦方向或提供沿接触面的角度。")
            if scene == "incline":
                f_deg = resolve_incline_force_angle(f_label, actual_ang, raw_ang, friction_dir=friction_dir)
                ox, oy = (contact_x, contact_y) if role in {"normal", "friction"} else (cx, cy)
            else:
                if role == "gravity":
                    f_deg = -90.0
                    ox, oy = cx, cy
                elif role == "normal":
                    f_deg = 90.0
                    ox, oy = contact_x, contact_y
                elif role == "friction":
                    f_deg = 0.0 if (raw_ang is not None and abs(((raw_ang + 180.0) % 360.0) - 180.0) <= 30.0) else 180.0
                    ox, oy = contact_x, contact_y
                else:
                    f_deg = -90.0 if raw_ang is None else raw_ang
                    ox, oy = cx, cy
            f_rad = math.radians(f_deg)
            f_len, _ = _coerce_angle_deg(force.get("length", 170), base_ang=170.0, default=170.0)
            f_len = max(60.0, min(280.0, abs(f_len)))
            ex, ey = ox + f_len * math.cos(f_rad), oy - f_len * math.sin(f_rad)
            line(((ox, oy), (ex, ey)), 5)
            ux_a, uy_a = math.cos(f_rad), -math.sin(f_rad)
            nx_a, ny_a = -uy_a, ux_a
            draw.polygon([(ex, ey), (ex - ux_a * 22 + nx_a * 11, ey - uy_a * 22 + ny_a * 11),
                          (ex - ux_a * 22 - nx_a * 11, ey - uy_a * 22 - ny_a * 11)], fill=0)
            place_free([((ex + ux_a * 28, ey + uy_a * 28), "mm"),
                        ((ex + nx_a * 28, ey + ny_a * 28), "mm")], f_label, face=font, halo=True, fallback=True)
    if spec.get("title"):
        label((750, 38), spec["title"], face=title_font)
