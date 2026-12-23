import io
import json
import zipfile
from unittest.mock import Mock
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend import paper_ai
from backend.main import create_app
from backend.design import package, parse_reply, design_system


def test_pack_is_portable_and_contains_no_scripts():
    data = {"name":"contrast-test", "description":"用途：辨析", "body":"换例子检查迁移"}
    with zipfile.ZipFile(io.BytesIO(package(data))) as z:
        assert z.namelist() == ["contrast-test/SKILL.md"]
        assert data["body"] in z.read(z.namelist()[0]).decode()
    for bad in ("../a","A B","con","bad--name","aa-"):
        with pytest.raises(HTTPException):
            package(dict(data,name=bad))


def test_selected_skills():
    for mode in ("基础补弱", "专项训练"):
        prompt = design_system(mode)
        assert "removal signal" not in prompt
        assert "distractors" not in prompt
        assert "区分两种可能原因" not in prompt
        assert "differentiated-instruction" not in prompt
        assert "quiz-generator" not in prompt
    with pytest.raises(HTTPException):
        parse_reply('{"steps":123}')


def test_confirmed_single_call(tmp_path,monkeypatch):
    fake=Mock()
    fake.settings.max_tokens=8192
    monkeypatch.setattr(paper_ai,"client",lambda:fake)
    client=TestClient(create_app(tmp_path))
    for task,value in [
        ("plan",{"goal":"目标","evidence":"表现","steps":["练习"],"question":"已学到哪里？"}),
        ("author",{"name":"contrast","description":"说明","body":"方法"})
    ]:
        fake.reset_mock()
        fake.chat.return_value=SimpleNamespace(content=json.dumps(value),served_model="fake",usage_known=False,finish_reason="stop")
        url="/api/design/"+task
        assert client.post(url,json={"prompt":"test"}).status_code==403
        assert not fake.chat.called
        result=client.post(url,json={"prompt":"test"},headers={"Origin":"http://testserver","X-Paper-Action":task})
        assert result.status_code==200
        assert fake.chat.call_count==1
        assert all(result.json()[k]==v for k,v in value.items())


def test_plan_limits_win_over_generated_target():
    from backend.structured import unpack
    plan=parse_reply(json.dumps({"goal":"纠错","evidence":"展开","steps":["独立做"],"count":3}))
    raw={"title":"数学","target":{"count":4},"sections":[{"name":"变式","points":1,
         "questions":[{"stem":str(i),"answer":"a"} for i in range(4)]}]}
    result=unpack(json.dumps(raw),plan)
    assert "目标为 3 题，实际为 4 题" in result["warning"]
    assert "4. 3" in result["text"]
