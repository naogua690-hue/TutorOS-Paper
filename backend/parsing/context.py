"""Context for text parser."""
from __future__ import annotations

from backend.parsing.grammar import (
    _ANSWER_RE,
    _EXPLANATION_RE,
    _GROUP_END_RE,
    _PAPER_END_RE,
    _QUESTION_RE,
    _RUBRIC_RE,
    _SECTION_RE,
    _SUBPART_RE,
)


def has_upcoming_answer_line(lines: list[tuple[int, int, str]], from_idx: int) -> bool:
    checked = 0
    k = from_idx + 1
    while k < len(lines) and checked < 6:
        s = lines[k][2].strip()
        k += 1
        if not s:
            continue
        checked += 1
        if _ANSWER_RE.match(s):
            return True
        if _SECTION_RE.match(s) or _GROUP_END_RE.match(s) or _PAPER_END_RE.match(s):
            return False
    return False


def has_upcoming_subpart(lines: list[tuple[int, int, str]], from_idx: int) -> bool:
    k = from_idx + 1
    while k < len(lines):
        raw_line = lines[k][2]
        s = raw_line.strip()
        k += 1
        if not s:
            continue
        # Indented lines immediately following 答案： are multiline answer continuations, never new student subparts.
        if raw_line.startswith((" ", "\t")):
            return False
        if _SUBPART_RE.match(s):
            return True
        if (
            _SECTION_RE.match(s)
            or _GROUP_END_RE.match(s)
            or _PAPER_END_RE.match(s)
            or _QUESTION_RE.match(s)
            or _EXPLANATION_RE.match(s)
            or _RUBRIC_RE.match(s)
        ):
            return False
        return False
    return False


def has_upcoming_next_subpart(lines: list[tuple[int, int, str]], from_idx: int) -> bool:
    """Return True if a subsequent non-indented subpart (e.g. (2)/（2）) appears before the next question/answer boundary."""
    k = from_idx + 1
    while k < len(lines):
        raw_line = lines[k][2]
        s = raw_line.strip()
        k += 1
        if not s:
            continue
        if raw_line.startswith((" ", "\t")):
            continue
        if _SUBPART_RE.match(s):
            return True
        if (
            _SECTION_RE.match(s)
            or _GROUP_END_RE.match(s)
            or _PAPER_END_RE.match(s)
            or _QUESTION_RE.match(s)
            or _ANSWER_RE.match(s)
            or _EXPLANATION_RE.match(s)
            or _RUBRIC_RE.match(s)
        ):
            return False
    return False
