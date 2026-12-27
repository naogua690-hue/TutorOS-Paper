"""Scales for subject diagrams."""
from __future__ import annotations

import math


def _nice_scale(peak, ticks=4):
    raw_step = peak / ticks
    magnitude = 10 ** math.floor(math.log10(raw_step))
    for factor in (1, 2, 5, 10):
        step = factor * magnitude
        if step >= raw_step - 1e-12:
            y_max = math.ceil(peak / step - 1e-12) * step
            count = max(1, int(round(y_max / step)))
            return y_max, count, step
    return peak, ticks, raw_step


def _nice_axis_ticks(low, high, target_ticks=8, *, include_bounds=False):
    """Generate clean 1/2/5×10^k ticks for coordinate axes and number lines (prefers integers)."""
    span = high - low
    if span <= 0:
        return [], 1.0
    raw_step = span / max(2, target_ticks)
    magnitude = 10 ** math.floor(math.log10(raw_step))
    candidates = [factor * magnitude for factor in (1, 2, 5, 10) if factor * magnitude >= raw_step - 1e-12]
    step = float(candidates[0]) if candidates else raw_step
    if span >= 2:
        for cand in candidates:
            if abs(cand - round(cand)) < 1e-9 and span / cand >= 3:
                step = float(round(cand))
                break
    start_k = math.ceil(low / step - 1e-9)
    end_k = math.floor(high / step + 1e-9)
    ticks = []
    for k in range(start_k, end_k + 1):
        val = k * step
        if abs(val) < 1e-12:
            val = 0.0
        elif abs(val - round(val)) < 1e-9:
            val = float(round(val))
        else:
            val = round(val, 10)
        if include_bounds:
            if low - 1e-9 <= val <= high + 1e-9:
                ticks.append(val)
        else:
            if low + 1e-9 <= val <= high - 1e-9:
                ticks.append(val)
    return ticks, step
