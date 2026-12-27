"""Illustrations for structured."""
from __future__ import annotations

import re


def _clean_diagram_alt(value, default="题图"):
    text = re.sub(r"[\r\n]+", " ", str(value or "")).replace("|", "/").strip()
    return text[:100] or default


def route_quantity(spec, stem):
    """Only reinterpret a chart when the task explicitly requests a quantity model."""
    from backend.figures.normalize import _normalize_diagram_spec
    spec = _normalize_diagram_spec(spec)
    if spec.get("kind") not in {"bar", "line", "pie", "segment"}:
        return spec
    context = f"{stem} {spec.get('alt', '')} {spec.get('title', '')}"
    if spec["kind"] != "segment":
        if re.search("统计图|柱状图|条形图|折线图|扇形图|饼图", stem):
            return spec
        if re.search("装置图|细胞结构图|电路图|光路图|受力图|实验装置示意图", stem):
            raise ValueError("结构或装置示意图不能用统计图代替。")
        if spec["kind"] != "bar":
            return spec
        if not re.search("线段图|实物(?:个数)?图|看图列式|看图计算", context):
            return spec
        if re.search("线段|全长|米|路程|已修|未修|相差|比.{1,12}[长短]", context):
            spec["kind"] = "segment"
        elif re.search("实物|个数图|多少倍|几倍|每盒|[盒箱袋朵支颗枚本]", context):
            spec["kind"] = "objects"
        else:
            raise ValueError("看图列式缺少明确的数量关系，请提供线段或实物分组。")
    if spec["kind"] == "segment" and re.search("多少倍|几倍", stem):
        spec.update(mode="multiple", unknown="ratio")
    if spec["kind"] == "segment" and not spec.get("mode") and "factor" in spec:
        spec["mode"] = "multiple"
    if spec["kind"] == "segment" and not spec.get("mode"):
        if re.search("一共|共长|全长|总长|合计|总数", context):
            spec["mode"] = "sum"
        elif re.search("相差|差多少|比.{1,15}[长短多少]", context):
            spec["mode"] = "difference"
        elif re.search(r"(?:多少|几|[一二两三四五六七八九十\d])倍", context):
            spec["mode"] = "multiple"
    return spec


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
        raw_spec = route_quantity(raw_spec, stem)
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


_STATS_FIG_REF_RE = re.compile(r"图\s*\d+|柱状图|条形图|折线图|统计图")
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
    if len(set(units)) > 1 or len(set(labels)) != len(labels):
        return None, passage_text
    if re.search("线段图|实物图|看图列式|装置图|电路图|结构图|受力图|扇形图|饼图", combined):
        return None, passage_text
    # A figure number plus numbers can just as easily describe a device or a sketch.
    if not re.search("柱状图|条形图|条形统计图|折线图|折线统计图|统计图", combined):
        if not (re.search("变化|趋势", combined) and re.search("数据|单位|统计", title_line)):
            return None, passage_text
    unit = units[0] if units else ""
    if not unit and title_line:
        um = re.search(r"单位\s*[:：]?\s*([亿元万家%人吨]+)", title_line)
        if um:
            unit = um.group(1)
    chart_kind = "line" if (re.search("折线(?:统计)?图", combined) or "变化" in title_line or "趋势" in title_line) else "bar"
    if re.search("柱状图|条形(?:统计)?图", combined):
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
