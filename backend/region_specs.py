"""Lightweight local storage for reusable region exam specs (zero hardcoded syllabi)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any
import uuid

from backend.store import default_data_dir
from backend.text_parser import parse_paste_text

_lock = Lock()
_MAX_SPEC_CHARS = 2000
_SECTION_TYPE_LABELS = {
    "choice": "选择题",
    "true_false": "判断题",
    "fill": "填空题",
    "calculation": "计算题",
    "solution": "解答题",
    "short_answer": "简答题",
    "reading": "阅读理解",
    "cloze": "完形填空",
    "grammar": "语法填空",
    "word_bank": "选词填空",
    "task_reading": "任务型阅读",
    "translation": "翻译",
    "writing": "写作",
    "general": "综合",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def _clean_text(value: Any, max_len: int = _MAX_SPEC_CHARS) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return text[:max_len]


def _extract_from_document(doc: dict[str, Any]) -> str:
    """Distill 5-8 concise plain-text lines summarizing a PaperDocument structure."""
    meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
    sections = doc.get("sections") if isinstance(doc.get("sections"), list) else []
    lines: list[str] = []

    header_parts: list[str] = []
    title = str(meta.get("title") or "").strip()
    if title:
        header_parts.append(f"参考卷：{title}")
    grade = str(meta.get("grade") or "").strip()
    if grade:
        header_parts.append(f"年级：{grade}")
    minutes = meta.get("minutes")
    if isinstance(minutes, int) and not isinstance(minutes, bool) and minutes > 0:
        header_parts.append(f"时长：{minutes} 分钟")
    if header_parts:
        lines.append(" · ".join(header_parts))

    total_q = 0
    total_score = 0.0
    section_lines: list[str] = []
    has_passage = False
    has_word_bank = False
    has_writing = False
    for idx, sec in enumerate(sections, 1):
        if not isinstance(sec, dict):
            continue
        sec_type = str(sec.get("section_type") or "general")
        sec_title = re.sub(r"^[一二三四五六七八九十百]+[、.．]\s*", "", str(sec.get("title") or "")).strip()
        label = _SECTION_TYPE_LABELS.get(sec_type, sec_type)
        groups = sec.get("groups") if isinstance(sec.get("groups"), list) else []
        q_count = 0
        sec_score = 0.0
        default_each = sec.get("score_each")
        for grp in groups:
            if not isinstance(grp, dict):
                continue
            if (grp.get("passage_body") or "").strip():
                has_passage = True
            if grp.get("word_bank"):
                has_word_bank = True
            for q in (grp.get("questions") or []):
                if not isinstance(q, dict):
                    continue
                q_count += 1
                pts = q.get("points_value")
                if isinstance(pts, (int, float)) and not isinstance(pts, bool):
                    sec_score += float(pts)
                elif isinstance(default_each, (int, float)) and not isinstance(default_each, bool):
                    sec_score += float(default_each)
        if sec_type == "writing":
            has_writing = True
        total_q += q_count
        total_score += sec_score
        if q_count:
            title_part = f"{sec_title}（{label}）" if sec_title and sec_title != label else label
            score_part = f"，约 {sec_score:g} 分" if sec_score > 0 else ""
            if isinstance(default_each, (int, float)) and not isinstance(default_each, bool) and default_each > 0:
                score_part = f"，每题 {default_each:g} 分（共 {sec_score:g} 分）"
            section_lines.append(f"{idx}. {title_part}：{q_count} 题{score_part}")

    if total_q:
        summary = f"全卷共 {total_q} 题"
        if total_score > 0:
            summary += f"，满分 {total_score:g} 分"
        lines.append(summary)

    # Cap total spec lines around 5-8 concise lines.
    max_sec_lines = max(1, 6 - len(lines))
    if len(section_lines) > max_sec_lines:
        lines.extend(section_lines[: max_sec_lines - 1])
        lines.append(f"其余还有 {len(section_lines) - (max_sec_lines - 1)} 个大题按同风格延续")
    else:
        lines.extend(section_lines)

    notes: list[str] = []
    if has_passage:
        notes.append("含共享材料/短文")
    if has_word_bank:
        notes.append("含选词词库")
    if has_writing:
        notes.append("含写作与评分要点")
    if notes:
        lines.append("卷面特征：" + "、".join(notes))

    return "\n".join(lines[:8])


def extract_spec_summary(
    *,
    document: dict[str, Any] | None = None,
    raw_text: str = "",
    subject_id: str = "general",
) -> str:
    """Distill 5-8 lines of reusable exam structure from a PaperDocument or pasted exam text."""
    if isinstance(document, dict) and document.get("sections"):
        return _extract_from_document(document)
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("请提供真题文字或当前试卷内容。")
    parsed = parse_paste_text(text, subject_id=subject_id or "general")
    if parsed["summary"]["question_count"] > 0:
        return _extract_from_document(parsed["draft"])
    # Fallback: pick heading-like lines or first 6 concise lines without hardcoding any region.
    raw_lines = [line.strip() for line in text.replace("\r\n", "\n").splitlines() if line.strip()]
    heading_re = re.compile(r"^(?:[一二三四五六七八九十]+[、.．]|大题\s*[:：]|第[一二三四五六七八九十\d]+(?:部分|大题)|题型|分值|满分|时长)")
    picked = [line[:120] for line in raw_lines if heading_re.match(line)]
    if len(picked) < 3:
        picked = [line[:120] for line in raw_lines[:6]]
    return "\n".join(picked[:8])


class RegionSpecStore:
    """Thread-safe atomic JSON file store at <data_dir>/region_specs.json."""

    def __init__(self, data_dir: Path | str | None = None):
        root = Path(data_dir).resolve() if data_dir is not None else default_data_dir()
        self.root = root
        self.path = root / "region_specs.json"

    def _read_all_unlocked(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict) and item.get("id")]

    def _write_all_unlocked(self, items: list[dict[str, Any]]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(items, ensure_ascii=False, indent=2)
        tmp: Path | None = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", dir=self.root, prefix="region_specs.", delete=False) as fh:
                tmp = Path(fh.name)
                fh.write(payload)
            tmp.replace(self.path)
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass

    def list_specs(
        self,
        *,
        region: str | None = None,
        subject_id: str | None = None,
        grade: str | None = None,
    ) -> list[dict[str, Any]]:
        with _lock:
            items = self._read_all_unlocked()
        if region is not None and region.strip():
            r_norm = _norm(region)
            items = [x for x in items if _norm(x.get("region")) == r_norm]
        if subject_id is not None and subject_id.strip():
            s_norm = _norm(subject_id)
            items = [x for x in items if _norm(x.get("subject_id")) == s_norm]
        if grade is not None and grade.strip():
            g_norm = _norm(grade)
            items = [x for x in items if _norm(x.get("grade")) in (g_norm, "")]
        items.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
        return items

    def match_spec(self, region: str, subject_id: str, grade: str = "") -> dict[str, Any] | None:
        """Exact (region, subject_id, grade) first, then wildcard grade=''."""
        r_norm = _norm(region)
        s_norm = _norm(subject_id)
        g_norm = _norm(grade)
        if not r_norm or not s_norm:
            return None
        with _lock:
            items = self._read_all_unlocked()
        exact: dict[str, Any] | None = None
        wildcard: dict[str, Any] | None = None
        for item in sorted(items, key=lambda x: str(x.get("updated_at") or ""), reverse=True):
            if _norm(item.get("region")) != r_norm or _norm(item.get("subject_id")) != s_norm:
                continue
            item_grade = _norm(item.get("grade"))
            if g_norm and item_grade == g_norm and exact is None:
                exact = item
            elif not item_grade and wildcard is None:
                wildcard = item
        return exact or wildcard

    def upsert_spec(self, payload: dict[str, Any], spec_id: str | None = None) -> dict[str, Any]:
        region = str(payload.get("region") or "").strip()
        subject_id = str(payload.get("subject_id") or "").strip()
        grade = str(payload.get("grade") or "").strip()
        spec_text = _clean_text(payload.get("spec_text"))
        blueprint = payload.get("blueprint") if isinstance(payload.get("blueprint"), dict) else None
        if not region:
            raise ValueError("请填写地区名称。")
        if not subject_id:
            raise ValueError("请选择学科。")
        if not spec_text and not blueprint:
            raise ValueError("请填写 5～8 行规格说明或结构化蓝图。")
        if not spec_text and blueprint:
            sec_list = blueprint.get("sections") if isinstance(blueprint.get("sections"), list) else []
            spec_text = "\n".join(
                f"{idx}. {s.get('title') or s.get('type') or '大题'}"
                for idx, s in enumerate(sec_list[:8], 1)
                if isinstance(s, dict)
            ) or f"{region} {subject_id} 结构化蓝图"
        name = str(payload.get("name") or "").strip() or (
            f"{region} {grade}{subject_id}" if grade else f"{region} {subject_id}"
        )
        target_id = str(spec_id or payload.get("id") or "").strip() or f"spec_{uuid.uuid4().hex[:10]}"
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", target_id):
            raise ValueError("非法的规格卡 ID。")
        source_status = str(payload.get("source_status") or "custom").strip().lower()
        if source_status not in ("verified", "custom", "general"):
            source_status = "custom"
        record: dict[str, Any] = {
            "id": target_id,
            "name": name[:80],
            "region": region[:60],
            "subject_id": subject_id[:40],
            "grade": grade[:30],
            "spec_text": spec_text,
            "source_status": source_status,
            "updated_at": _now_iso(),
        }
        if payload.get("exam_type"):
            record["exam_type"] = str(payload.get("exam_type")).strip()[:40]
        if payload.get("applicable_year"):
            record["applicable_year"] = str(payload.get("applicable_year")).strip()[:20]
        if payload.get("edition"):
            record["edition"] = str(payload.get("edition")).strip()[:60]
        if blueprint is not None:
            record["blueprint"] = blueprint
        with _lock:
            items = self._read_all_unlocked()
            replaced = False
            for idx, existing in enumerate(items):
                if existing.get("id") == target_id:
                    items[idx] = record
                    replaced = True
                    break
            if not replaced:
                items.append(record)
            self._write_all_unlocked(items)
        return record

    def delete_spec(self, spec_id: str) -> bool:
        target = str(spec_id or "").strip()
        with _lock:
            items = self._read_all_unlocked()
            remaining = [x for x in items if x.get("id") != target]
            if len(remaining) == len(items):
                return False
            self._write_all_unlocked(remaining)
            return True
