"""Media for to material."""
from __future__ import annotations

from backend.domain.audience import STUDENT_ONLY_IMG_PREFIX, TEACHER_ONLY_IMG_PREFIX
from backend.figures.overlay import project
from typing import Any


def _filter_media_images_for_audience(media_list: list[dict[str, Any]], audience: str) -> list[dict[str, Any]]:
    """Select student/teacher image variants using alt prefix tags without changing the JSON schema."""
    imgs = [m for m in (media_list or []) if m.get("type") == "image"]
    if not imgs:
        return []
    is_student = audience == "student"
    out: list[dict[str, Any]] = []
    for index, m in enumerate(imgs):
        caption, layer = project(m, audience)
        alt = caption.lstrip() or "题图"
        is_t = alt.startswith(TEACHER_ONLY_IMG_PREFIX)
        is_s = alt.startswith(STUDENT_ONLY_IMG_PREFIX)
        if is_student:
            if is_t:
                continue
            clean_alt = alt.removeprefix(STUDENT_ONLY_IMG_PREFIX).strip() or "题图"
        else:
            following = imgs[index + 1] if index + 1 < len(imgs) else {}
            if is_s and str(following.get("alt") or "").lstrip().startswith(TEACHER_ONLY_IMG_PREFIX):
                continue
            clean_alt = alt.removeprefix(TEACHER_ONLY_IMG_PREFIX).removeprefix(STUDENT_ONLY_IMG_PREFIX).strip() or "题图"
        out.append({"type": "image", "storage": "local_store", "asset_id": m["asset_id"], "alt": clean_alt, **layer})
    return out
