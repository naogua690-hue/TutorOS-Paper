import math

import pytest

from backend.plot_expression import plot_function
from backend.text_parser import split_outside_math
from backend.to_material import _filter_media_images_for_audience


def test_table_is_transparent_but_unmarked_image_stops_pairing():
    media = [{"type": "image", "asset_id": str(i), "alt": alt} if alt else {"type": "table", "rows": []}
             for i, alt in enumerate(["【学生题图】甲", "", "【教师解析图】乙", "【学生题图】丙", "旧图", "【教师解析图】丁"])]
    for audience, expected in [("student", "034"), ("teacher", "2345"), ("teacher_quick", "2345")]:
        assert "".join(x["asset_id"] for x in _filter_media_images_for_audience(media, audience)) == expected


@pytest.mark.parametrize("expr", ["$a$$b$", "$a$$$b|c$$", r"$$a|b$$", r"$a\$b$"])
def test_adjacent(expr):
    assert split_outside_math(expr + "|x") == [expr, "x"]


@pytest.mark.parametrize(("expr", "expected"), [
    ("1e-3", .001), ("2E+3", 2000), ("1e-3x", .002), (".5E2(x+1)", 150), ("2e", 2 * math.e),
])
def test_exponents(expr, expected):
    assert plot_function(expr)[0](2) == pytest.approx(expected)
