"""M1 verification tests: slimmed SYSTEM_BASE_V2, RegionSpec V2, PaperSpec schema, and dual-parser parity."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend import paper_ai
from backend.region_specs import RegionSpecStore
from backend.structured import SYSTEM, SYSTEM_BASE_V2
from backend.text_parser import parse_paste_text

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_system_base_v2_is_free_of_legacy_subject_rules():
    # Protocol essentials must remain
    assert "JSON" in SYSTEM_BASE_V2
    assert "clarify" in SYSTEM_BASE_V2
    assert "diagram" in SYSTEM_BASE_V2
    assert "true_false" in SYSTEM_BASE_V2
    # Subject-specific authoring rules must be stripped out of backend base system
    for legacy_leak in ("语文病句", "轻绳只能承受拉力", "完形填空（cloze）", "高一语文", "市舶", "英文引语"):
        assert legacy_leak not in SYSTEM_BASE_V2, f"SYSTEM_BASE_V2 should not contain legacy rule: {legacy_leak}"
    assert "JSON 字符串内引语使用单引号或转义" in SYSTEM_BASE_V2
    assert len(SYSTEM_BASE_V2) < len(SYSTEM) // 2


def test_paper_ai_generate_routes_authoring_v2_to_slim_system():
    captured_messages = []

    class FakeReply:
        content = json.dumps({
            "target": {"count": 1, "points": 2, "minutes": 5},
            "title": "测试卷",
            "sections": [{
                "name": "填空题",
                "type": "fill",
                "points": 2,
                "instruction": "填空。",
                "questions": [{"stem": "She ____ (go) home.", "answer": "goes", "explanation": "三单。"}],
            }],
        }, ensure_ascii=False)
        served_model = "fake-model"
        prompt_tokens = 100
        completion_tokens = 50
        usage_known = True
        finish_reason = "stop"

    fake_ai = MagicMock()
    fake_ai.settings = MagicMock(provider="DeepSeek", base_url="https://api.deepseek.com", model="deepseek-chat", max_tokens=8192)

    def fake_chat(messages, **kwargs):
        captured_messages.append(messages)
        return FakeReply()

    fake_ai.chat.side_effect = fake_chat

    with patch.object(paper_ai, "client", return_value=fake_ai):
        paper_ai.generate("【一、本次命题规格】\n学科：英语", subject_id="english", authoring_v2=True)
        paper_ai.generate("【一、需求锁定】\n学科：英语", subject_id="english", authoring_v2=False)

    assert captured_messages[0][0]["content"] == SYSTEM_BASE_V2
    assert captured_messages[1][0]["content"] == SYSTEM


def test_region_spec_v2_backward_compatible_and_structured(tmp_path):
    store = RegionSpecStore(data_dir=tmp_path)
    # 1. Legacy V1 spec_text-only record still works
    v1 = store.upsert_spec({
        "region": "浙江温州",
        "subject_id": "english",
        "grade": "八年级",
        "spec_text": "1. 阅读理解 30分\n2. 完形填空 15分",
    })
    assert v1["source_status"] == "custom"
    assert "阅读理解" in v1["spec_text"]

    # 2. Structured V2 blueprint record without manual spec_text auto-generates summary
    v2 = store.upsert_spec({
        "region": "浙江",
        "subject_id": "english",
        "exam_type": "中考",
        "applicable_year": "2026",
        "source_status": "verified",
        "blueprint": {
            "sections": [
                {"id": "s_reading", "type": "reading", "title": "阅读理解", "groups": [{"id": "g1", "count": 15, "points": 2}]},
                {"id": "s_writing", "type": "writing", "title": "书面表达", "groups": [{"id": "g2", "count": 1, "points": 20}]},
            ]
        },
    })
    assert v2["source_status"] == "verified"
    assert v2["exam_type"] == "中考"
    assert v2["blueprint"]["sections"][0]["id"] == "s_reading"
    assert "阅读理解" in v2["spec_text"]


def test_dual_parser_tolerance_fixtures_parity_in_python():
    fixture_path = REPO_ROOT / "contracts" / "authoring-fixtures" / "parser_tolerance.json"
    fixtures = json.loads(fixture_path.read_text(encoding="utf-8"))
    for fx in fixtures:
        parsed = parse_paste_text(fx["raw"], subject_id="english")
        assert parsed["draft"]["meta"]["title"] == fx["expected_title"], fx["id"]
        assert parsed["summary"]["question_count"] == fx["expected_question_count"], fx["id"]
        assert parsed["summary"]["unparsed_count"] == fx["expected_unparsed_count"], fx["id"]


def test_paper_spec_schema_is_valid_json_with_required_keys():
    schema_path = REPO_ROOT / "contracts" / "PaperSpec.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert schema["title"] == "PaperSpec"
    assert set(schema["required"]) >= {"version", "id", "revision", "subject", "requirement", "sections"}
    assert schema["$defs"]["PaperSpecGroup"]["not"]["required"] == ["points", "itemPoints"]
