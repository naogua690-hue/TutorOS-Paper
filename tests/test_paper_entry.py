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
    assert c.get("/api/health").json()["paper_api"] == 4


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


def test_unpack_missing_title_and_section_name_fallback():
    from backend.text_parser import parse_paste_text

    # Real-world variant JSON omitting top-level title.
    no_title = {
        "target": {"count": 1, "points": 5, "minutes": None},
        "sections": [{
            "name": "错题变式练习",
            "type": "solution",
            "points": 5,
            "instruction": "写出解答过程。",
            "questions": [{
                "stem": "计算 $(-2) + 5 - 3$。",
                "answer": "0",
                "explanation": "从左到右计算：$3 - 3 = 0$。",
            }],
        }],
    }
    res = unpack(json.dumps(no_title, ensure_ascii=False))
    assert not res.get("needs_review")
    assert res["text"].startswith("标题：错题变式练习\n")
    parsed = parse_paste_text(res["text"], subject_id="math")
    assert parsed["summary"]["question_count"] == 1
    assert parsed["draft"]["meta"]["title"] == "错题变式练习"

    # Both title and section name omitted -> default fallbacks, still parseable.
    no_names = {
        "target": {"count": 1, "points": 2},
        "sections": [{
            "type": "choice",
            "points": 2,
            "questions": [{
                "stem": "下列哪项正确？",
                "options": ["甲", "乙", "丙", "丁"],
                "answer": "A",
                "explanation": "基础判断。",
            }],
        }],
    }
    res2 = unpack(json.dumps(no_names, ensure_ascii=False))
    assert not res2.get("needs_review")
    assert res2["text"].startswith("标题：未命名练习\n")
    assert "大题：选择题 | 选择题 | 2" in res2["text"]
    parsed2 = parse_paste_text(res2["text"], subject_id="general")
    assert parsed2["summary"]["question_count"] == 1
    assert parsed2["draft"]["meta"]["title"] == "未命名练习"

    # Truly invalid sections payload still falls back safely to needs_review.
    bad = unpack(json.dumps({"sections": "oops"}))
    assert bad.get("needs_review") is True
