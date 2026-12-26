"""Passages for to material."""
from __future__ import annotations

import re
from backend.exporters.projection.formatting import _table_to_markdown
from typing import Any


_PASSAGE_WB_PREFIX_RE = re.compile(
    r"^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$",
    re.I,
)


def _build_group_passage(grp: dict[str, Any]) -> str:
    parts: list[str] = []
    word_bank = grp.get("word_bank") or []
    if word_bank:
        parts.append("备选词：" + "　".join(word_bank))
    body = (grp.get("passage_body") or "").strip()
    if body:
        if word_bank:
            body_lines = body.splitlines()
            if body_lines and _PASSAGE_WB_PREFIX_RE.match(body_lines[0].strip()):
                body = "\n".join(body_lines[1:]).strip()
        if body:
            parts.append(body)
    task_options = grp.get("task_options") or []
    if task_options:
        parts.append("\n".join(task_options))
    for m in grp.get("media") or []:
        if m["type"] == "table":
            parts.append(_table_to_markdown(m["rows"]))
    return "\n\n".join(parts).strip()
