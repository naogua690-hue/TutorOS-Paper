import io
import json
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

from docx import Document
from fastapi.testclient import TestClient
import pypdfium2 as pdfium

from backend import paper_ai, setup_ai
from backend.draft_check import check_paper
from backend.main import create_app
from backend.print_rules import answer_area, is_binary_tf_options, normalize_true_false_stem, print_profile
from backend.region_specs import RegionSpecStore, extract_spec_summary
from backend.render_pdf import render_locked_document
from backend.render_word import _is_passage_inline_blank_only, render_word_bytes
from backend.structured import SYSTEM, unpack
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


def _pdf_text(pdf_bytes: bytes) -> str:
    text = ""
    with pdfium.PdfDocument(pdf_bytes) as pdf:
        for i in range(len(pdf)):
            page = pdf[i]
            tp = page.get_textpage()
            text += tp.get_text_range()
            tp.close()
            page.close()
    return text


def test_true_false_parse_render_word_and_pdf():
    assert is_binary_tf_options([{"key": "A", "text": "正确"}, {"key": "B", "text": "错误"}])
    assert is_binary_tf_options(["对", "错"])
    assert is_binary_tf_options(["T", "F"])
    assert not is_binary_tf_options([{"key": "A", "text": "Yes"}, {"key": "B", "text": "No"}])
    assert normalize_true_false_stem("地球绕着太阳转。") == "地球绕着太阳转。（\u3000\u3000）"
    assert normalize_true_false_stem("水在 100℃ 沸腾。 (   ) ") == "水在 100℃ 沸腾。（\u3000\u3000）"
    assert normalize_true_false_stem("三角形内角和是 180°。（\u3000\u3000）") == "三角形内角和是 180°。（\u3000\u3000）"

    raw = (
        "标题：科学判断小测\n"
        "大题：判断正误 | 判断题 | 2\n"
        "1. 声音可以在真空中传播。（  ）\n"
        "A. 正确\n"
        "B. 错误\n"
        "答案：B\n"
        "解析：声音需要介质传播。\n"
        "2. 地球围绕太阳公转。\n"
        "答案：√\n"
        "解析：常识。\n"
    )
    parsed = parse_paste_text(raw, subject_id="zj_science")
    doc = parsed["draft"]
    qs = [q for g in doc["sections"][0]["groups"] for q in g["questions"]]
    assert qs[0]["qtype"] == "true_false"
    assert qs[0]["options"] == []
    assert qs[0]["answers"] == ["错误"]
    assert qs[1]["qtype"] == "true_false"
    assert qs[1]["answers"] == ["√"]
    assert check_paper(doc)["errors"] == []

    # Also verify legacy anomalous choice doc with binary TF options renders cleanly.
    doc["meta"].update(
        id="tf_test",
        revision=1,
        version_digest="b" * 64,
        updated_at="2026-12-19T00:00:00Z",
    )
    doc["sections"][0]["groups"][0]["questions"].append({
        "id": "q_legacy_tf",
        "qtype": "choice",
        "stem": "光在同种均匀介质中沿直线传播。",
        "options": [{"key": "A", "text": "正确"}, {"key": "B", "text": "错误"}],
        "answers": ["A"],
        "explanation": "几何光学基本原理。",
        "subparts": [],
        "rubric": [],
        "media": [],
    })

    stu_word = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False)
    stu_doc = Document(io.BytesIO(stu_word.content))
    stu_text = "\n".join(p.text for p in stu_doc.paragraphs)
    assert "A. 正确" not in stu_text and "B. 错误" not in stu_text
    assert "声音可以在真空中传播。（\u3000\u3000）" in stu_text
    assert "地球围绕太阳公转。（\u3000\u3000）" in stu_text
    assert "光在同种均匀介质中沿直线传播。（\u3000\u3000）" in stu_text

    stu_pdf = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    pdf_txt = _pdf_text(stu_pdf.content)
    assert "正确" not in pdf_txt and "错误" not in pdf_txt
    assert "（" in pdf_txt and "）" in pdf_txt

    tea_word = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
    tea_text = "\n".join(p.text for p in Document(io.BytesIO(tea_word.content)).paragraphs)
    assert "错误" in tea_text
    assert "√" in tea_text
    assert "正确" in tea_text
    assert "声音需要介质传播。" in tea_text


def test_structured_unpack_true_false_strips_options():
    assert "true_false" in SYSTEM
    payload = {
        "title": "是非判断",
        "target": {"count": 1, "points": 2},
        "sections": [
            {
                "name": "判断题",
                "type": "true_false",
                "points": 2,
                "questions": [
                    {
                        "stem": "所有的偶数都是合数。",
                        "options": ["正确", "错误"],
                        "answer": "B",
                        "explanation": "2 是偶数也是质数。",
                    }
                ],
            }
        ],
    }
    res = unpack(json.dumps(payload))
    assert "A. 正确" not in res["text"]
    assert "B. 错误" not in res["text"]
    assert "答案：错误" in res["text"]


def test_grammar_passage_inline_blanks_no_duplicate_bare_rows():
    assert _is_passage_inline_blank_only({"stem": ""})
    assert _is_passage_inline_blank_only({"stem": "(1)"})
    assert _is_passage_inline_blank_only({"stem": "（4）"})
    assert _is_passage_inline_blank_only({"stem": "____"})
    assert _is_passage_inline_blank_only({"stem": "(1)____"})
    assert not _is_passage_inline_blank_only({"stem": "(1) (go)"})
    assert not _is_passage_inline_blank_only({"stem": "She ____ (go) home."})
    assert not _is_passage_inline_blank_only({"stem": "(1)", "options": ["a", "b"]})

    raw = (
        "标题：读写综合\n"
        "大题：阅读理解 | reading | 2\n"
        "材料：\n"
        "Ben loves cycling to the park every Sunday.\n"
        "材料结束\n"
        "1. What does Ben love?\n"
        "A. Cycling\nB. Swimming\nC. Running\nD. Singing\n"
        "答案：A\n解析：第一句。\n"
        "2. When does he go?\n"
        "A. Friday\nB. Monday\nC. Sunday\nD. Tuesday\n"
        "答案：C\n解析：第一句。\n"
        "3. Where does he go?\n"
        "A. Zoo\nB. Park\nC. School\nD. Mall\n"
        "答案：B\n解析：第一句。\n"
        "组结束\n"
        "大题：语法填空 | grammar | 1\n"
        "材料：\n"
        "Yesterday Mia (1)____ (go) to the library and (2)____ (borrow) two books. "
        "She (3)____ (read) one story, (4)____ (write) a note, and (5)____ (go) home happily.\n"
        "材料结束\n"
        "4. (1)\n答案：went\n解析：过去式。\n"
        "5. (2)\n答案：borrowed\n解析：过去式。\n"
        "6. (3)\n答案：read\n解析：过去式。\n"
        "7. (4)\n答案：wrote\n解析：过去式。\n"
        "8. (5)\n答案：went\n解析：过去式。\n"
        "组结束\n"
    )
    doc = parse_paste_text(raw, subject_id="english")["draft"]
    doc["meta"].update(
        id="sample3_fix",
        revision=1,
        version_digest="c" * 64,
        updated_at="2026-12-19T00:00:00Z",
    )

    stu_word = render_locked_document(doc, audience="student", fmt="word", preset="a4_1", show_binding_line=False)
    stu_text = "\n".join(p.text for p in Document(io.BytesIO(stu_word.content)).paragraphs)
    assert "(4)" in stu_text and "(8)" in stu_text
    for bad in ("4. (1)", "5. (2)", "6. (3)", "7. (4)", "8. (5)", "4.\u00a0(1)", "5.\u00a0(2)"):
        assert bad not in stu_text

    stu_pdf = render_locked_document(doc, audience="student", fmt="pdf", preset="a4_1", show_binding_line=False)
    pdf_txt = _pdf_text(stu_pdf.content)
    for bad in ("4. (1)", "5. (2)", "6. (3)", "7. (4)", "8. (5)"):
        assert bad not in pdf_txt

    tea_word = render_locked_document(doc, audience="teacher", fmt="word", preset="a4_1", show_binding_line=False)
    tea_text = "\n".join(p.text for p in Document(io.BytesIO(tea_word.content)).paragraphs)
    for ans in ("went", "borrowed", "read", "wrote"):
        assert ans in tea_text


def test_custom_ai_settings_and_no_secret_leak(tmp_path, monkeypatch):
    from pathlib import Path
    monkeypatch.setenv("TUTOROS_PAPER_DATA_DIR", str(tmp_path))
    tutor_candidate = Path.home() / "Documents" / "ChatGPT" / "TutorOS"
    if tutor_candidate.is_dir():
        monkeypatch.setenv("TUTOROS_HOME", str(tutor_candidate))
        assert setup_ai.tutor_root() == tutor_candidate.resolve()
    fake_store: dict = {}
    api_mod, llm_mod = setup_ai.modules()

    def fake_read(_path):
        cfg = fake_store.get("cfg")
        return cfg.text if cfg else None

    def fake_save(_path, cfg):
        fake_store["cfg"] = cfg

    monkeypatch.setattr(api_mod, "read_credentials", fake_read)
    monkeypatch.setattr(api_mod, "save_configuration", fake_save)

    secret_key = "sk-test-secret-value-123456"
    saved = setup_ai.save_settings(
        provider="Custom",
        base_url="https://example.org/v1/chat/completions",
        model="my-custom-model",
        api_key=secret_key,
    )
    assert saved["available"] is True
    assert saved["model"] == "my-custom-model"
    assert saved["base_url"] == "https://example.org/v1"
    assert saved["provider"] == "Custom"
    assert secret_key not in json.dumps(saved)

    # Updating model without re-entering API key preserves stored key.
    updated = setup_ai.save_settings(
        provider="Custom",
        base_url="https://example.org/v1",
        model="my-custom-model-v2",
        api_key="",
    )
    assert updated["model"] == "my-custom-model-v2"
    assert fake_store["cfg"].text.api_key == secret_key
    assert secret_key not in json.dumps(updated)

    # API routes enforce same-origin + X-Paper-Action and never leak secret_key.
    c = TestClient(create_app(tmp_path))
    assert c.post("/api/ai/config", json={"provider": "Custom"}).status_code == 403
    assert c.post("/api/ai/reset").status_code == 403
    headers = {"Origin": "http://testserver", "X-Paper-Action": "config"}
    r = c.post(
        "/api/ai/config",
        headers=headers,
        json={"provider": "Custom", "base_url": "https://proxy.example/v1", "model": "proxy-llm"},
    )
    assert r.status_code == 422
    assert secret_key not in r.text
    assert fake_store["cfg"].text.base_url == "https://example.org/v1"
    new_key = "sk-replacement-example"
    r = c.post("/api/ai/config", headers=headers, json={
        "provider": "Custom", "base_url": "https://proxy.example/v1", "model": "proxy-llm", "api_key": new_key,
    })
    assert r.status_code == 200
    assert new_key not in r.text
    assert fake_store["cfg"].text.api_key == new_key
    assert r.json()["model"] == "proxy-llm"
    assert secret_key not in r.text

    status_r = c.get("/api/ai/status")
    assert status_r.status_code == 200
    assert status_r.json()["model"] == "proxy-llm"
    assert secret_key not in status_r.text

    # Non-DeepSeek custom endpoint must receive reasoning=False even for math!
    fake_client = Mock()
    fake_client.settings = llm_mod.LLMSettings(
        api_key=secret_key,
        base_url="https://proxy.example/v1",
        model="proxy-llm",
        provider="Custom",
    )
    fake_client.chat.return_value = SimpleNamespace(
        content="测试卷", served_model="proxy-llm", usage_known=False, finish_reason="stop"
    )
    monkeypatch.setattr(paper_ai, "client", lambda: fake_client)
    gen_r = c.post(
        "/api/ai/generate",
        headers={"Origin": "http://testserver", "X-Paper-Action": "generate"},
        json={"prompt": "学科：数学\n练方程", "subject_id": "math"},
    )
    assert gen_r.status_code == 200
    assert fake_client.chat.call_args.kwargs["reasoning"] is False


def test_region_specs_crud_matching_and_extract(tmp_path):
    store = RegionSpecStore(data_dir=tmp_path)
    wild = store.upsert_spec({
        "name": "示例地区通用英语卡",
        "region": "示例市",
        "subject_id": "english",
        "grade": "",
        "spec_text": "1. 阅读理解 2 篇\n2. 语法填空 1 篇\n3. 写作 1 篇",
    })
    assert store.match_spec("示例市", "english", "八年级")["id"] == wild["id"]

    exact = store.upsert_spec({
        "name": "示例地区八年级英语卡",
        "region": "示例市",
        "subject_id": "english",
        "grade": "八年级",
        "spec_text": "1. 完形填空\n2. 阅读理解\n3. 语法填空",
    })
    assert store.match_spec("示例市", "english", "八年级")["id"] == exact["id"]
    assert store.match_spec("示例市", "english", "九年级")["id"] == wild["id"]
    assert store.match_spec("其他市", "english", "八年级") is None

    c = TestClient(create_app(tmp_path))
    list_r = c.get("/api/region-specs", params={"region": "示例市", "subject_id": "english", "grade": "八年级"})
    assert list_r.status_code == 200
    assert list_r.json()["matched"]["id"] == exact["id"]

    created = c.post("/api/region-specs", json={
        "name": "测试卡片",
        "region": "测试地区",
        "subject_id": "math",
        "grade": "七年级",
        "spec_text": "1. 选择题 10 题\n2. 填空题 6 题\n3. 解答题 8 题",
    })
    assert created.status_code == 200
    cid = created.json()["spec"]["id"]

    upd = c.put(f"/api/region-specs/{cid}", json={
        "name": "测试卡片v2",
        "region": "测试地区",
        "subject_id": "math",
        "grade": "七年级",
        "spec_text": "1. 选择题 8 题\n2. 填空题 6 题\n3. 解答题 6 题",
    })
    assert upd.status_code == 200
    assert upd.json()["spec"]["name"] == "测试卡片v2"

    ext = c.post("/api/region-specs/extract", json={
        "raw_text": (
            "标题：七年级数学期中\n"
            "大题：选择题 | choice | 3\n1. 1+1=?\nA. 1\nB. 2\n答案：B\n解析：加法。\n"
            "大题：判断题 | true_false | 2\n2. 0是自然数。\n答案：正确\n解析：定义。\n"
        ),
        "subject_id": "math",
    })
    assert ext.status_code == 200
    spec_text = ext.json()["spec_text"]
    assert "选择题" in spec_text and "判断题" in spec_text

    assert c.delete(f"/api/region-specs/{cid}").status_code == 200
    assert c.delete(f"/api/region-specs/{cid}").status_code == 404
    assert extract_spec_summary(raw_text="一、听力\n二、阅读理解\n三、书面表达\n")

    # Grade-specific card with omitted query grade returns gentle unmatched_grade_count hint.
    store.upsert_spec({
        "name": "示例社会八年级卡",
        "region": "示例区",
        "subject_id": "zj_social",
        "grade": "八年级",
        "spec_text": "1. 选择题\n2. 材料分析题",
    })
    miss = c.get("/api/region-specs", params={"region": "示例区", "subject_id": "zj_social"})
    assert miss.status_code == 200
    assert miss.json()["matched"] is None
    assert miss.json()["unmatched_grade_count"] == 1
    hit = c.get("/api/region-specs", params={"region": "示例区", "subject_id": "zj_social", "grade": "八年级"})
    assert hit.status_code == 200
    assert hit.json()["matched"] is not None
    assert hit.json()["unmatched_grade_count"] == 0


def test_general_open_subjective_questions_get_answer_lines():
    profile = print_profile("zj_social")
    area_5, lines_5 = answer_area(
        {"stem": "根据材料，简述这一事件的历史意义。", "points_value": 5},
        "general",
        profile,
    )
    assert area_5 == "lines" and 3 <= lines_5 <= 5

    area_3, lines_3 = answer_area(
        {"stem": "说明其主要原因。", "points_value": 3},
        "general",
        profile,
    )
    assert area_3 == "lines" and 3 <= lines_3 <= 5

    # Objective / fill / choice / true_false MUST remain unaffected.
    assert answer_area({"stem": "1+1=?", "options": ["1", "2"], "points_value": 5}, "general", profile) == ("none", 0)
    assert answer_area({"stem": "首都名称是____。", "points_value": 3}, "general", profile) == ("none", 0)
    assert answer_area({"stem": "地球绕太阳转。", "points_value": 5}, "true_false", profile) == ("none", 0)
    assert answer_area({"stem": "请选择正确项。", "options": ["A", "B"], "points_value": 5}, "choice", profile) == ("none", 0)

    # End-to-end Word rendering emits TOSLine paragraphs for general 5-point open questions.
    raw = (
        "标题：综合材料小练\n"
        "大题：材料综合题 | general | 5\n"
        "1. 结合材料分析该变化带来的两方面影响。\n"
        "答案：一方面促进发展，另一方面提出新挑战。\n"
        "解析：辩证分析。\n"
    )
    doc = parse_paste_text(raw, subject_id="zj_social")["draft"]
    mat = to_material(doc, audience="student")
    docx_bytes = render_word_bytes(mat, "student")
    word_doc = Document(io.BytesIO(docx_bytes))
    line_paras = [p for p in word_doc.paragraphs if getattr(p.style, "style_id", "") == "TOSLine"]
    assert len(line_paras) >= 3


def test_paper_ai_generate_returns_token_breakdown_and_passthrough(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    payload = json.dumps({
        "title": "小测",
        "target": {"count": 1, "points": 2},
        "sections": [
            {
                "name": "判断题",
                "type": "true_false",
                "points": 2,
                "questions": [
                    {"stem": "2 是偶数。", "answer": "正确", "explanation": "定义。"}
                ],
            }
        ],
    })
    fake = MagicMock()
    fake.settings = SimpleNamespace(model="deepseek-chat", max_tokens=4096, provider="DeepSeek", base_url="https://api.deepseek.com")
    monkeypatch.setattr(paper_ai, "client", lambda: fake)

    # Known usage returns exact integer breakdown and total.
    fake.chat.return_value = SimpleNamespace(
        content=payload,
        served_model="deepseek-chat",
        usage_known=True,
        prompt_tokens=320,
        completion_tokens=960,
        finish_reason="stop",
    )
    res = paper_ai.generate("出一道判断题", subject_id="math")
    assert res["tokens"] == 1280
    assert res["prompt_tokens"] == 320
    assert res["completion_tokens"] == 960
    assert res["usage_known"] is True
    assert "大题：判断题 | 判断题 | 2" in res["text"]
    assert "| true_false |" not in res["text"]

    # Round-trip through backend paste parser preserves section_type == "true_false".
    parsed = parse_paste_text(res["text"], subject_id="math")["draft"]
    assert parsed["sections"][0]["section_type"] == "true_false"

    # Unknown or invalid usage returns None / False cleanly (backward-compatible).
    fake.chat.return_value = SimpleNamespace(
        content=payload,
        served_model="deepseek-chat",
        usage_known=False,
        prompt_tokens=10,
        completion_tokens=20,
        finish_reason="stop",
    )
    unknown = paper_ai.generate("出一道判断题", subject_id="math")
    assert unknown["tokens"] is None
    assert unknown["prompt_tokens"] is None
    assert unknown["completion_tokens"] is None
    assert unknown["usage_known"] is False

    # Missing/bool attributes when usage_known=True still degrade safely to None / False.
    fake.chat.return_value = SimpleNamespace(
        content=payload,
        served_model="deepseek-chat",
        usage_known=True,
        prompt_tokens=True,
        completion_tokens=50,
        finish_reason="stop",
    )
    bad_usage = paper_ai.generate("出一道判断题", subject_id="math")
    assert bad_usage["tokens"] is None
    assert bad_usage["prompt_tokens"] is None
    assert bad_usage["completion_tokens"] is None
    assert bad_usage["usage_known"] is False

    # Verify /api/ai/generate HTTP route passes token fields through verbatim.
    fake.chat.return_value = SimpleNamespace(
        content=payload,
        served_model="deepseek-chat",
        usage_known=True,
        prompt_tokens=400,
        completion_tokens=880,
        finish_reason="stop",
    )
    c = TestClient(create_app())
    resp = c.post(
        "/api/ai/generate",
        headers={"x-paper-action": "generate", "origin": "http://testserver"},
        json={"prompt": "出一道判断题", "subject_id": "math"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["tokens"] == 1280
    assert body["prompt_tokens"] == 400
    assert body["completion_tokens"] == 880
    assert body["usage_known"] is True


def test_structured_unpack_uses_chinese_section_labels():
    payload = {
        "title": "综合检测",
        "target": {"count": 3, "points": 17},
        "sections": [
            {"name": "判断正误", "type": "true_false", "points": 2, "questions": [{"stem": "地球是球体。", "answer": "正确", "explanation": "常识。"}]},
            {"name": "短文阅读", "type": "reading", "points": 5, "questions": [{"stem": "主旨是什么？", "options": ["A", "B", "C"], "answer": "A", "explanation": "首句。"}]},
            {"name": "写作表达", "type": "writing", "points": 10, "questions": [{"stem": "写一段话。", "answer": "范文", "explanation": "扣题。", "rubric": ["内容完整", "语言通顺"]}]},
        ],
    }
    res = unpack(json.dumps(payload))
    assert "大题：判断正误 | 判断题 | 2" in res["text"]
    assert "大题：短文阅读 | 阅读理解 | 5" in res["text"]
    assert "大题：写作表达 | 书面表达 | 10" in res["text"]
    for code in ("| true_false |", "| reading |", "| writing |"):
        assert code not in res["text"]
    parsed = parse_paste_text(res["text"], subject_id="english")["draft"]
    assert [s["section_type"] for s in parsed["sections"]] == ["true_false", "reading", "writing"]
