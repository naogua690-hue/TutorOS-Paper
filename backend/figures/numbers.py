"""Numbers for subject diagrams."""
from __future__ import annotations

import math
import re


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 10**6:
        raise ValueError("坐标须在 ±1000000 内。")
    return float(value)


def _coerce_angle_deg(value, *, base_ang: float = 30.0, default: float = -90.0) -> tuple[float, bool]:
    """Parse numeric, degree-suffixed, or simple symbolic angle expressions (e.g. 'θ', '90+θ', '-90°').

    Returns (angle_degrees, is_symbolic). Never raises on unrecognized strings; falls back to default.
    """
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isfinite(value) and abs(value) <= 10**6:
            return float(value), False
        return float(default), False
    if not isinstance(value, str):
        return float(default), False
    s = value.strip()
    if not s:
        return float(default), False
    # Clean degree markers, LaTeX \theta, whitespace, and fullwidth signs
    norm = (
        s.replace("°", "")
        .replace("度", "")
        .replace(r"\circ", "")
        .replace(r"\degree", "")
        .replace(r"\theta", "θ")
        .replace("＋", "+")
        .replace("－", "-")
        .replace("−", "-")
        .replace(" ", "")
        .replace("\u3000", "")
        .lower()
        .replace("theta", "θ")
    )
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", norm):
        return float(norm), False
    if "θ" in norm:
        # Evaluate safe linear combinations of numbers and θ (e.g. "90+θ", "θ-180", "+θ", "-θ", "270-θ").
        if re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|θ)(?:[+-](?:\d+(?:\.\d+)?|θ))*", norm):
            total = 0.0
            for tok in re.findall(r"[+-]?(?:\d+(?:\.\d+)?|θ)", norm):
                if tok in ("θ", "+θ"):
                    total += base_ang
                elif tok == "-θ":
                    total -= base_ang
                else:
                    total += float(tok)
            return total, True
        return float(base_ang), True
    return float(default), False


def _range(values):
    low, high = map(_number, values)
    if high <= low:
        raise ValueError("绘图范围的下限必须小于上限。")
    return low, high
