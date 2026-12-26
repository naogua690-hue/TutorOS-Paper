"""Fields for structured."""
from __future__ import annotations

from backend.docx_helpers import unescape_literal_newlines


def field(value):
    if value is None:
        return ""
    if isinstance(value,list):
        return "|".join(field(x) for x in value)
    return unescape_literal_newlines(str(value)).strip().replace("\r", "").replace("\n", "\n  ")
