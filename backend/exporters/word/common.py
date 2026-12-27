"""Common for render word."""
from __future__ import annotations

import re
from typing import Callable


ImageResolver = Callable[[dict], bytes]


def filename(subject: str, title: str, audience: str, extension: str) -> str:
    def clean(s):
        return re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "", str(s or "")).strip(" .")[:72]

    label = {
        "student": "学生卷",
        "teacher": "教师版",
        "teacher_quick": "简答版",
        "error_notebook": "错题本",
    }.get(audience, "教师版")
    return f"{clean(subject) or '综合'}_{clean(title) or '练习'}_{label}.{extension}"
