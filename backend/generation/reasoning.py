"""Reasoning for paper ai."""
from __future__ import annotations

import re
from backend.generation.requirements import extract_teacher_requirement


_REASONING_SUBJECTS = {"math", "zj_science", "science", "physics", "chemistry", "biology"}
_GEO_SUBJECTS = {"geography"}
_HUMANITIES_SUBJECTS = {"english", "chinese", "zj_social", "social"}
_SMALL_QUIZ_RE = re.compile(r"随堂|小测|小练|默写")
_GEO_REASONING_RE = re.compile(r"高中|高一|高二|高三|自然地理|选考|高考|综合|模拟|压轴|期中|期末")
_HARD_HUMANITIES_RE = re.compile(
    r"高中|高一|高二|高三|中考|高考|选考|压轴|综合测试|综合试卷|综合卷|单元|月考|模拟卷|期中|期末|全卷|整卷|双材料|跨时空"
)
_TARGET_POINTS_RE = re.compile(r"(?:满分|总分|目标总量[^\n]{0,12}?)\s*[:：]?\s*(\d{2,3})\s*分")
_TARGET_COUNT_RE = re.compile(r"(?:目标总量\s*[:：]?\s*|全卷共\s*)(\d{1,3})\s*小题")
_BLUEPRINT_SECTION_LINE_RE = re.compile(r"^\s*\d+\.\s+.+\|\s*type=", re.MULTILINE)
_DURATION_MIN_RE = re.compile(r"(?:时长|时间|用时|建议时间|考试时间)\s*[:：]?\s*(\d{2,3})\s*分钟|(\d{2,3})\s*分钟")


def _extract_points_hint(text: str) -> int | None:
    m = _TARGET_POINTS_RE.search(text or "")
    return int(m.group(1)) if m else None


def _extract_count_hint(text: str) -> int | None:
    m = _TARGET_COUNT_RE.search(text or "")
    return int(m.group(1)) if m else None


def _extract_minutes_hint(text: str) -> int | None:
    m = _DURATION_MIN_RE.search(text or "")
    if not m:
        return None
    raw = m.group(1) or m.group(2)
    return int(raw) if raw else None


def needs_reasoning(subject_id, prompt="", task="generate"):
    """Enable reasoning by complexity: always for STEM; for humanities/geography on complex or multi-section papers."""
    if task != "generate":
        return False
    sid = (subject_id or "").strip().lower()
    text = prompt or ""
    source_req = extract_teacher_requirement(text) or text
    pts = _extract_points_hint(source_req) or _extract_points_hint(text)
    q_count = _extract_count_hint(text)
    bp_sections = len(_BLUEPRINT_SECTION_LINE_RE.findall(text))
    mins = _extract_minutes_hint(source_req) or _extract_minutes_hint(text)
    is_full_exam_signal = (
        (pts is not None and pts >= 60)
        or (q_count is not None and q_count >= 12)
        or (bp_sections >= 2)
        or (mins is not None and mins >= 45)
        or bool(re.search(r"期中|期末|全卷|整卷|综合试卷|综合卷|模拟卷|中考|高考|选考", source_req))
    )
    is_small_quiz = bool(_SMALL_QUIZ_RE.search(source_req)) and not is_full_exam_signal
    is_hard_large = (
        is_full_exam_signal
        or bool(_HARD_HUMANITIES_RE.search(source_req))
        or bool(_HARD_HUMANITIES_RE.search(text))
    )

    if sid in _REASONING_SUBJECTS:
        return True
    if sid in _GEO_SUBJECTS:
        return (not is_small_quiz) and (bool(_GEO_REASONING_RE.search(source_req)) or is_hard_large)
    if sid in _HUMANITIES_SUBJECTS:
        return (not is_small_quiz) and is_hard_large
    match = re.search(r"学科\s*[:：]\s*([^\n，,]+)", text)
    if match:
        label = match.group(1).strip()
        if any(k in label for k in ("数学", "科学", "物理", "化学", "生物", "奥数")):
            return True
        if "地理" in label:
            return (not is_small_quiz) and (bool(_GEO_REASONING_RE.search(source_req)) or is_hard_large)
        if any(k in label for k in ("英语", "语文", "社会", "历史", "道法", "政治")):
            return (not is_small_quiz) and is_hard_large
    if re.search(r"(?:生物|遗传).{0,8}(?:概率|计算|比例|基因型|表现型)|奥数", text):
        return True
    return False
