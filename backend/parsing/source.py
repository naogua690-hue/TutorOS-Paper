"""Source for text parser."""
from __future__ import annotations




def _line_spans(raw_source: str) -> list[tuple[int, int, str]]:
    """Return (start_cp, end_cp, line_without_eol) using exact Unicode code-point indices."""
    spans: list[tuple[int, int, str]] = []
    n = len(raw_source)
    pos = 0
    while pos < n:
        nl = raw_source.find("\n", pos)
        if nl == -1:
            end = n
            next_pos = n
        else:
            end = nl - 1 if (nl > pos and raw_source[nl - 1] == "\r") else nl
            next_pos = nl + 1
        spans.append((pos, end, raw_source[pos:end]))
        pos = next_pos
    return spans
