from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend import paper_ai
from backend.main import create_app
from backend.text_parser import parse_paste_text


def test_preserve_dialogue_and_unknown_content():
    raw = "大题：单选 | choice | 2\n1. — Have you ever been to Beijing?\n— Yes, I went there two years ago.\nA. Yes\nB. No\n答案：A\n— unrelated\n"
    result = parse_paste_text(raw, subject_id="english")
    doc = result["draft"]
    q = doc["sections"][0]["groups"][0]["questions"][0]
    assert "two years ago" in q["stem"]
    assert q["answers"] == ["A"]
    assert doc["sources"][0]["raw_source"] == raw
    assert doc["unparsed_blocks"][0]["raw"] == "— unrelated"


def test_direct_generation_requires_same_origin(tmp_path, monkeypatch):
    fake = Mock()
    fake.settings.max_tokens = 16000
    fake.chat.return_value = SimpleNamespace(content="测试卷", served_model="mock", usage_known=False, finish_reason="stop")
    monkeypatch.setattr(paper_ai, "client", lambda: fake)
    c = TestClient(create_app(tmp_path))
    headers = {"Origin": "http://localhost:9000", "X-Paper-Action": "generate"}
    path = "/api/ai/generate"
    assert c.post(path, headers=headers, json={"prompt": "test"}).status_code == 403
    headers["Origin"] = "http://testserver"
    assert c.post(path, headers=headers, json={"prompt": " "}).status_code == 422
    assert not fake.chat.called
    assert c.post(path, headers=headers, json={"prompt": "test"}).json()["text"] == "测试卷"
    assert fake.chat.call_count == 1
    assert fake.chat.call_args.kwargs["max_tokens"] == 8192
    fake.chat.side_effect = RuntimeError("private")
    response = c.post(path, headers=headers, json={"prompt": "test"})
    assert response.status_code == 502 and "private" not in response.text
    assert fake.chat.call_count == 2

def test_structured_math_and_dialogue():
    import json
    from backend.structured import unpack
    fields = {"title": "测试",
              "sections": [{"name": "综合", "type": "fill", "points": 2, "questions": [
                  {"stem": "— When did you see her?\n— I ____ her yesterday.", "answer": "saw", "explanation": "过去"},
                  {"stem": "$2+2=$ ____", "answer": 4, "explanation": "加法"}]}]}
    draft = parse_paste_text(unpack(json.dumps(fields))["text"])["draft"]
    assert not draft["unparsed_blocks"]
    assert len(draft["sections"][0]["groups"]) == 2
    first = draft["sections"][0]["groups"][0]["questions"][0]
    assert "yesterday" in first["stem"] and not first["options"]
    assert unpack('{"clarify":"范围？"}') == {"clarify":"范围？"}
    assert unpack("incomplete")["text"] == "incomplete"


def test_ocr_requires_same_origin(tmp_path):
    c = TestClient(create_app(tmp_path))
    assert c.post("/api/ocr",content=b"test").status_code == 403
