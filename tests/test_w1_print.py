from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.to_material import _filter_media_images_for_audience
from backend.draft_check import collect_unready_p0_items
from backend.text_parser import parse_paste_text


def test_old_images_and_pairs():
    images = [{"type": "image", "asset_id": str(i), "alt": alt} for i, alt in
              enumerate(["旧图", "【学生题图】孤立", "【学生题图】基础", "【教师解析图】解析"])]
    assert [m["asset_id"] for m in _filter_media_images_for_audience(images, "student")] == ["0", "1", "2"]
    assert [m["asset_id"] for m in _filter_media_images_for_audience(images, "teacher")] == ["0", "1", "3"]


def test_student_asset_readiness():
    doc = parse_paste_text("1. 如图所示，求面积。\n答案：5")["draft"]
    q = doc["sections"][0]["groups"][0]["questions"][0]
    q["media"] = [{"type":"image","asset_id":"a"*64,"alt":"【教师解析图】答案"}]
    assert collect_unready_p0_items(doc)
    q["media"][0]["alt"] = "旧卷"
    assert not collect_unready_p0_items(doc)
    assert collect_unready_p0_items(doc, has_asset=lambda _: False)


@pytest.mark.parametrize("key", ["skip_invalid", "allow_unready", "compact"])
def test_export_strict_flags(tmp_path, key):
    with TestClient(create_app(tmp_path)) as c:
        r = c.post("/api/papers/a/export", json={key: "false"})
        assert r.status_code == 422 and key in r.json()["detail"]


def test_origins(tmp_path, monkeypatch):
    lan = "http://192.168.2.3:18799"
    with TestClient(create_app(tmp_path), base_url=lan) as c:
        assert c.get("/api/health").status_code == 403
        monkeypatch.setenv("TUTOROS_PAPER_ALLOWED_ORIGINS", lan)
        assert c.post("/api/parse", json={}, headers={"origin":lan}).status_code == 200
        assert c.post("/api/parse", json={}, headers={"origin":lan+"1"}).status_code == 403
    for local in ["http://localhost:5173", "http://127.0.0.1:18799", "http://[::1]:8790"]:
        with TestClient(create_app(tmp_path), base_url=local) as c:
            assert c.post("/api/parse", json={}, headers={"origin":local}).status_code == 200
