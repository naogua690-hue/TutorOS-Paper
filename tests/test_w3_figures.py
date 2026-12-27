import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from backend.diagrams import render_diagram, build_split_diagram_specs
from backend.domain.media import _filter_media_images_for_audience
from backend.figures.overlay import TAG, project
from backend.main import create_app
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


@pytest.mark.parametrize("spec", [
    dict(kind="timeline", events=[dict(year=1900, label="甲"), dict(year=1920, label="乙")]),
    dict(kind="ticket", event="Fair", date="June 10", time="9 AM", seat="B", price="$10"),
    dict(kind="meter", min=0, max=10, value=4, unit="A"),
    dict(kind="circuit", closed=False), dict(kind="circuit", closed=True)
])
def test_templates(spec):
    raw = render_diagram(spec, sanitize=True)
    assert raw == render_diagram(spec)
    with Image.open(io.BytesIO(raw)) as image:
        assert image.mode == "L" and image.size == (1500, 900)


@pytest.mark.parametrize("spec", [
    dict(kind="timeline", events=[dict(year=1900, label="A"), dict(year=1890, label="B")]),
    dict(kind="meter", min=0, max=1, value=2, unit="A"),
    dict(kind="circuit", closed="false"),
    dict(kind="force_diagram", forces=[dict(label="f")]),
    dict(kind="force_diagram", forces=[dict(label="f", angle=150)]),
    dict(kind="triangle", points=[[1, 3], [0, 0], [4, 0]], right_angles=["ABC"]),
    dict(kind="number_line", range=[0, 2], interval=[0, 4, True, True]),
])
def test_impossible_or_ambiguous(spec):
    with pytest.raises(ValueError):
        render_diagram(spec)


def test_friction_not_assumed():
    for scene in ("incline", "horizontal"):
        _, teacher, _ = build_split_diagram_specs(dict(kind="force_diagram", scene=scene, motion="rest"),
                                                   stem="粗糙表面静止一物块，另有外力。")
        assert [f["label"] for f in teacher["forces"]] == ["G", "N"]


def test_layer_exports(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    buf = io.BytesIO()
    Image.new("RGB", (600, 300), "yellow").save(buf, "PNG")
    aid = app.state.store.save_asset(buf.getvalue())
    doc = parse_paste_text("标题：配图验证\n大题：计算|general|5\n1. 如图所示，求和。\n答案：5\n解析：加法。")["draft"]
    layer = dict(version=aid, crop=[25, 0, 0, 0], gray=True, facts="secret",
                 marks=[dict(x=50, y=50, text="KEY", audience="teacher")])
    doc["sections"][0]["groups"][0]["questions"][0]["media"] = [
        dict(type="image", asset_id=aid, alt="图"+TAG+json.dumps(layer))]
    meta = app.state.store.create_paper(doc)["meta"]
    for audience in ("student", "teacher", "teacher_quick"):
        for fmt in ("word", "pdf"):
            response = client.post("/api/papers/"+meta["id"]+"/export", json=dict(
                audience=audience, format=fmt, revision=meta["revision"], version_digest=meta["version_digest"],
                print_profile=meta["print_profile"]))
            assert response.status_code == 200, response.content[:300]
            source = io.BytesIO(response.content)
            if fmt == "word":
                with zipfile.ZipFile(source) as z:
                    assert b"secret" not in z.read("word/document.xml")
                    images = [Image.open(io.BytesIO(z.read(n))) for n in z.namelist() if n.startswith("word/media/")]
            else:
                pages = list(PdfReader(source).pages)
                assert pages and all(page.extract_text().strip() for page in pages)
                images = [im.image for page in pages for im in page.images]
            if audience == "teacher_quick":
                assert not images
                continue
            img = images[0]
            assert abs(img.width/img.height-1.5) < .01
            assert (img.convert("L").getextrema()[0] < 60) == (audience == "teacher")
    assert app.state.store.get_asset(aid) == buf.getvalue()


def test_fragment_keeps_choice_order_and_word_bank():
    from backend.structured import unpack

    payload = dict(title="练习", sections=[
        dict(name="选择题", type="choice", points=1, questions=[
            dict(stem=f"选择 {n}", answer="A", options=["one", "two", "three", "four"])
            for n in range(4)]),
        dict(name="选词填空", type="word_bank", points=1, word_bank=["am", "is"],
             passage="I (1)____ here.", questions=[dict(stem="(1)____", answer="am")])])
    result = unpack(json.dumps(payload), {"fragment": True})
    doc = parse_paste_text(result["text"])["draft"]
    assert doc["sections"][1]["groups"][0]["word_bank"] == ["am", "is"]
    rows = [q for g in doc["sections"][0]["groups"] for q in g["questions"]]
    assert len(rows) == 4
    assert all(q["answers"] == ["A"] and q["options"][0]["text"] == "one" for q in rows)


@pytest.mark.parametrize(
    "image",
    [
        {"type": "image", "asset_id": "a1"},
        {"type": "image", "asset_id": "a2", "alt": None},
    ],
    ids=["missing_alt", "null_alt"],
)
def test_project_and_media_filter_handle_missing_or_null_alt(image):
    doc = parse_paste_text("标题：无alt测试\n大题：计算|general|5\n1. 如图所示。\n答案：1")["draft"]
    doc["sections"][0]["groups"][0]["questions"][0]["media"] = [dict(image)]
    for audience in ("student", "teacher", "teacher_quick"):
        assert project(image, audience) == ("", {})
        filtered = _filter_media_images_for_audience([image], audience)
        assert filtered == [
            {"type": "image", "storage": "local_store", "asset_id": image["asset_id"], "alt": "题图"},
        ]
        material = to_material(doc, audience)
        q_media = material["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["content"]
        assert q_media == [
            {"type": "image", "storage": "local_store", "asset_id": image["asset_id"], "alt": "题图"},
        ]
