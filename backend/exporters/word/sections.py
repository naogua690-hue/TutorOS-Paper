"""Sections for render word."""
from __future__ import annotations

from backend.docx_helpers import groups
from itertools import groupby


def _sections(material: dict):
    spec = material["resolved_spec"]
    if "math_items" in material:
        for i, items in groupby(material["math_items"], key=lambda q: q["section"]):
            yield spec["sections"][i], groups(items), spec["sections"][i].get("student_direction", "")
    else:
        for i, s in enumerate(spec["sections"]):
            yield s, material["paper"]["sections"][i]["groups"], material["chapters"][i]["blocks"][0]["student_direction"]
