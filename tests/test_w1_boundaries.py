import io
import math
import zipfile
import warnings

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from backend.local_ai import normalize_base_url
from backend.main import create_app
from backend.plot_expression import plot_function
from backend.text_parser import parse_paste_text


@pytest.mark.parametrize("raw,expected", [("2x-3",1),("x^2+2(x+1)",10),("sin(pi/2)",1),
                                          ("1/x",.5), ("sqrt(x+2)",2), ("abs(-x)",2)])
def test_plot(raw, expected):
    assert math.isclose(plot_function(raw)[0](2), expected)


@pytest.mark.parametrize("bad", ["x^9", "x^1000", "other(x)", "x.attr", "x[0]", "x+"*45+"1"])
def test_plot_bounds(bad):
    with pytest.raises(ValueError):
        plot_function(bad)


def test_private_models():
    for host in ("localhost", "127.0.0.1", "192.168.20.4", "172.16.1.1", "10.0.0.9", "[::1]"):
        assert normalize_base_url("http://" + host + ":11434/v1")
    with pytest.raises(ValueError):
        normalize_base_url("http://example.org/v1")


def test_invalid_zip(tmp_path):
    c = TestClient(create_app(tmp_path))
    for name in ("manifest.json", "other.txt"):
        out = io.BytesIO()
        with warnings.catch_warnings(), zipfile.ZipFile(out, "w") as zf:
            warnings.simplefilter("ignore", UserWarning)
            for key in ("manifest.json", "paper.json", name):
                zf.writestr(key, "{}")
        result = c.post("/api/papers/import-bundle", files={"file": ("test.zip", out.getvalue())})
        assert result.status_code == 422
        assert c.get("/api/papers").json()["papers"] == []


def test_webp_audience_exports(tmp_path):
    app = create_app(tmp_path)
    c = TestClient(app)
    ids = []
    for color in ("red", "blue"):
        buf = io.BytesIO()
        Image.new("RGB", (240, 120), color).save(buf, "WEBP", lossless=True)
        res = c.post("/api/assets", files={"file": ("image.webp", buf.getvalue())})
        ids.append(res.json()["asset_id"])
    draft = parse_paste_text("标题：W1 示范卷\n大题：计算|general|5\n1. 如图所示，计算 $2+3$。\n答案：5\n解析：加法。")["draft"]
    q = draft["sections"][0]["groups"][0]["questions"][0]
    q["media"] = [{"type": "image", "asset_id": aid, "alt": tag} for aid,tag in zip(ids, ["【学生题图】学生图","【教师解析图】教师图"])]
    saved = app.state.store.create_paper(draft)
    meta = saved["meta"]
    for audience in ("student", "teacher", "teacher_quick"):
        for fmt in ("word", "pdf"):
            r = c.post("/api/papers/"+meta["id"]+"/export", json=dict(
                audience=audience, format=fmt, revision=meta["revision"], version_digest=meta["version_digest"],
                print_profile=meta["print_profile"]))
            assert r.status_code == 200, r.content[:300]
            if fmt == "word":
                with zipfile.ZipFile(io.BytesIO(r.content)) as docx:
                    images = [p for p in docx.namelist() if p.startswith("word/media/")]
                    assert len(images) == (0 if audience == "teacher_quick" else 1)
                    if images:
                        assert images[0].endswith(".png")
                        pixel = Image.open(io.BytesIO(docx.read(images[0]))).convert("RGB").getpixel((0,0))
                        assert pixel == ((255,0,0) if audience == "student" else (0,0,255))
            else:
                pages = PdfReader(io.BytesIO(r.content)).pages
                assert len(pages) > 0
                pictures = [img.image.convert("RGB") for page in pages for img in page.images]
                if audience != "teacher_quick":
                    assert pictures
                    red, _, blue = pictures[0].getpixel((0, 0))
                    assert (red > blue) == (audience == "student")
    for aid in ids:
        assert app.state.store.get_asset(aid)[:4] == b"RIFF"


def test_subpart_asset_bundle_roundtrip(tmp_path):
    source = create_app(tmp_path / "source")
    destination = create_app(tmp_path / "destination")
    content = io.BytesIO()
    Image.new("RGB", (64, 32), "white").save(content, "PNG")
    aid = source.state.store.save_asset(content.getvalue())
    draft = parse_paste_text("1. 计算下列各题。\n答案：3")["draft"]
    draft["sections"][0]["groups"][0]["questions"][0]["subparts"] = [
        {"id": "part_1", "stem": "如图所示", "answers": ["3"],
         "media": [{"type": "image", "asset_id": aid, "alt": "分问图"}]}
    ]
    doc = source.state.store.create_paper(draft)
    bundle = TestClient(source).get("/api/papers/" + doc["meta"]["id"] + "/bundle")
    assert bundle.status_code == 200
    out = TestClient(destination).post("/api/papers/import-bundle", files={"file": ("test.zip", bundle.content)})
    assert out.status_code == 201, out.text
    assert destination.state.store.get_asset(aid) == content.getvalue()
