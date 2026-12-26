"""Illustrations for structured."""
from __future__ import annotations

import re


def _clean_diagram_alt(value, default="题图"):
    text = re.sub(r"[\r\n]+", " ", str(value or "")).replace("|", "/").strip()
    return text[:100] or default


def _try_render_diagram(raw_spec, *, alt, stem="", answers=None, save_asset=None, label="题图"):
    """Validate/sanitize/render a diagram spec (with student/teacher split when applicable). Never raises."""
    if raw_spec is None or raw_spec == "":
        return [], []
    notes = []
    if not isinstance(raw_spec, dict):
        return [], [f"{label}规格不是 JSON 对象，已跳过配图。"]
    clean_alt = _clean_diagram_alt(raw_spec.get("alt") or alt, default="题图")
    try:
        from backend.diagrams import (
            STUDENT_ONLY_IMG_PREFIX,
            TEACHER_ONLY_IMG_PREFIX,
            build_split_diagram_specs,
            check_diagram_completeness,
            render_diagram,
        )
        student_spec, teacher_spec, split_notes = build_split_diagram_specs(raw_spec, stem=stem, answers=answers)
        notes.extend(f"{label}：{msg}" for msg in split_notes)
        if student_spec is not None:
            notes.extend(f"{label}：{msg}" for msg in check_diagram_completeness(student_spec, stem))
        entries = []
        if student_spec is not None and teacher_spec is not None:
            s_bytes = render_diagram(student_spec, alt=clean_alt, stem=stem, answers=answers, sanitize=False)
            t_bytes = render_diagram(teacher_spec, alt=clean_alt, stem=stem, answers=answers, sanitize=False)
            if save_asset is not None:
                s_aid = save_asset(s_bytes)
                t_aid = save_asset(t_bytes)
                for aid in (s_aid, t_aid):
                    if not isinstance(aid, str) or not re.fullmatch(r"[a-f0-9]{64}", aid):
                        raise ValueError("资产 ID 格式无效。")
                entries.append((s_aid, f"{STUDENT_ONLY_IMG_PREFIX}{clean_alt}"))
                entries.append((t_aid, f"{TEACHER_ONLY_IMG_PREFIX}{clean_alt}"))
        elif teacher_spec is not None:
            t_bytes = render_diagram(teacher_spec, alt=clean_alt, stem=stem, answers=answers, sanitize=False)
            if save_asset is not None:
                t_aid = save_asset(t_bytes)
                if not isinstance(t_aid, str) or not re.fullmatch(r"[a-f0-9]{64}", t_aid):
                    raise ValueError("资产 ID 格式无效。")
                entries.append((t_aid, f"{TEACHER_ONLY_IMG_PREFIX}{clean_alt}"))
        elif student_spec is not None:
            png_bytes = render_diagram(student_spec, alt=clean_alt, stem=stem, answers=answers, sanitize=False)
            if save_asset is not None:
                asset_id = save_asset(png_bytes)
                if not isinstance(asset_id, str) or not re.fullmatch(r"[a-f0-9]{64}", asset_id):
                    raise ValueError("资产 ID 格式无效。")
                entries.append((asset_id, clean_alt))
        return entries, notes
    except Exception as exc:
        notes.append(f"{label}未能生成（已跳过配图）：{exc}")
        return [], notes


_STATS_FIG_REF_RE = re.compile(r"图\s*\d+|柱状图|折线图|统计图")
_STATS_DATA_LINE_RE = re.compile(
    r"^\s*([^\s:：|,，\t\u3000]{1,14})\s*(?:[:：\t\u3000 ]+)\s*(\d+(?:\.\d+)?)\s*(亿元|万元|万人|万家|%|％|元|人|吨)?\s*$"
)


def _synthesize_stats_diagram_from_passage(passage_text: str, extra_text: str = "") -> tuple[dict | None, str]:
    """P1-04 fallback: synthesize a bar/line chart spec when material cites '图 1' + >=3 label/value rows without diagram JSON."""
    combined = f"{passage_text}\n{extra_text}"
    if not _STATS_FIG_REF_RE.search(combined):
        return None, passage_text
    raw_lines = str(passage_text or "").splitlines()
    labels: list[str] = []
    values: list[float] = []
    data_indices: list[int] = []
    units: list[str] = []
    title_line = ""
    for idx, line in enumerate(raw_lines):
        if _STATS_FIG_REF_RE.search(line) and not title_line and len(line.strip()) <= 60:
            title_line = line.strip()
        m = _STATS_DATA_LINE_RE.match(line)
        if m:
            lbl, val_s, unit = m.group(1), m.group(2), m.group(3) or ""
            # Avoid accidentally turning numbered questions like "1. 2023" into chart bars
            if re.fullmatch(r"\d+\.?", lbl):
                continue
            labels.append(lbl)
            values.append(float(val_s))
            data_indices.append(idx)
            if unit:
                units.append("%" if unit == "％" else unit)
    if len(labels) < 3 or len(labels) > 12 or max(values) <= 0:
        return None, passage_text
    unit = units[0] if units else ""
    if not unit and title_line:
        um = re.search(r"单位\s*[:：]?\s*([亿元万家%人吨]+)", title_line)
        if um:
            unit = um.group(1)
    chart_kind = "line" if ("折线图" in combined or "变化" in title_line or "趋势" in title_line) else "bar"
    if "柱状图" in combined:
        chart_kind = "bar"
    spec: dict = {
        "kind": chart_kind,
        "labels": labels,
        "values": values,
    }
    if title_line:
        spec["title"] = title_line
        spec["alt"] = title_line[:80]
    if unit:
        spec["y_label"] = unit
    # Drop raw naked number lines now represented inside the chart, keeping the caption/prose.
    idx_set = set(data_indices)
    cleaned_lines = [ln for i, ln in enumerate(raw_lines) if i not in idx_set]
    return spec, "\n".join(cleaned_lines).strip()
