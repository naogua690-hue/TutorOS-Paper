import json

from fastapi.testclient import TestClient

from backend.main import create_app
from backend.structured import unpack


def test_setup_requires_local_confirmation(tmp_path, monkeypatch):
    c = TestClient(create_app(tmp_path))
    monkeypatch.setattr("backend.setup_ai.configure", lambda: {"saved": False})
    url = "/api/ai/setup"
    assert c.post(url).status_code == 403
    headers = {"Origin": "http://testserver", "X-Paper-Action": "setup"}
    assert c.post(url, headers=headers).json() == {"saved": False}
    assert c.get("/api/health").json()["paper_api"] == 3


def test_warn_without_changing_teacher_draft():
    data = {"title":"例", "target":{"count":3,"points":6,"minutes":10},
            "sections":[{"name":"动词","points":2,"instruction":"每空一词",
                         "questions":[{"stem":"I ____ (run).","answer":"was running"}]}]}
    result = unpack(json.dumps(data))
    assert all(s in result['warning'] for s in ("第 1 题", "实际为 1 题", "实际为 2 分"))
    assert "was running" in result["text"] and result["minutes"] == 10
    data["target"].update(count=1,points=2)
    data["sections"][0]["questions"][0]["stem"] = "I ____ ____ (run)."
    assert "warning" not in unpack(json.dumps(data))


def test_no_score_is_still_editable():
    data = {"title":"例", "sections":[{"name":"计算","points":None,
            "questions":[{"stem":"2+2","answer":"4"}]}]}
    assert "1. 2+2" in unpack(json.dumps(data))["text"]


def test_duplicate_word_after_blank_is_only_a_warning():
    from backend.structured import repeated_boundary
    assert repeated_boundary("They ____ (look) up the word and ____.", "looked up|left")
    assert not repeated_boundary("They ____ (look) up the word.", "looked")
