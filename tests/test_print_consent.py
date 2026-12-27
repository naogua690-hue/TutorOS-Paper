"""Offline regression for graded alternatives and revision-bound draft consent."""
from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.exporters.preflight import plan_export
from backend.text_parser import parse_paste_text


def draft(points=2):
    return parse_paste_text(
        f"标题：练习\n大题：简答题 | 解答题 | {points}\n1. 请说明理由。\n答案：示例。\n解析：说明。",
        subject_id="math",
    )["draft"]


@pytest.mark.parametrize("points, lines, blocked", [
    (2, ["全部正确得2分。", "部分正确得1分。"], False),
    (2, ["内容正确且说明充分得2分。", "内容正确但未说明得1分。"], False),
    (2, ["内容正确得2分。", "理由正确得1分。"], True),
    (20, ["一类（18—20分）：清楚", "语言通顺", "二类（12—17分）：较清楚", "三类（12分以下）：需改进"], False),
    (20, ["内容（10分）", "表达（10分）", "一档（16—20分）", "二档（16分以下）"], False),
    (20, ["内容（12分）", "表达（10分）", "一档（16—20分）", "二档（16分以下）"], True),
    (6, ["第（1）问2分：理由1分", "依据1分", "第（2）问4分：判断2分", "推导2分"], False),
    (6, ["第（1）问2分：理由1分", "依据2分", "第（2）问4分：判断2分", "推导2分"], True),
])
def test_grading(points, lines, blocked):
    doc = draft(points)
    q = doc["sections"][0]["groups"][0]["questions"][0]
    q["rubric"] = lines
    assert bool(plan_export(doc)["unready_items"]) is blocked


@pytest.mark.parametrize("mixed", [False, True])
def test_paper_scope_and_draft_consent(tmp_path, mixed):
    client = TestClient(create_app(data_dir=tmp_path))
    doc = draft(10)
    doc["meta"]["title"] = "模拟卷（满分20分）"
    sec = doc["sections"][0]
    sec["student_direction"] = "任选一种方法作答"
    if mixed:
        sec["groups"][0]["questions"][0]["stem"] = "如图，求出图中线段长度。"
    meta = client.post("/api/papers", json=doc).json()["document"]["meta"]
    url = "/api/papers/" + meta["id"]
    identity = {k: meta[k] for k in ("revision", "version_digest")}
    plan = client.post(url + "/preflight", json=identity).json()
    items = plan["unready_items"]
    assert len(items) == 1 + int(mixed)
    assert "paper" not in plan["unready_question_ids"]
    assert plan["unready_question_nos"] == ([1] if mixed else [])
    assert any(i["scope"] == "paper" and not i["question_id"] for i in items)
    req = dict(identity, audience="student", format="word", print_profile=meta["print_profile"])
    blocked = client.post(url + "/export", json=req)
    assert blocked.status_code == 422
    assert ("第 1 题" in blocked.json()["message"]) == mixed
    assert "20 分" in blocked.json()["message"]
    assert client.post(url + "/preview", json=req).status_code == 200
    req.update(allow_unready=True, acknowledged_unready=[i for i in items if i["scope"] == "question"])
    assert client.post(url + "/export", json=req).status_code == 422
    req["acknowledged_unready"] = items
    response = client.post(url + "/export", json=req)
    assert response.status_code == 200
    assert response.headers["X-Paper-Unready-Draft"] == "true"
