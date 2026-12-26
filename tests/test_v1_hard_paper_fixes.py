"""Wave 1 V1.0 hard-paper regression tests (zero API tokens)."""
from __future__ import annotations

import json
import urllib.error
from io import BytesIO
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from backend import draft_check, local_ai, paper_ai, print_rules, render_word, structured
from backend.docx_helpers import normalize_option
from backend.local_ai import DeepSeekClient, LLMError, LLMReply, LLMSettings
from backend.math_omml import stack_legacy_fractions


class _FakeSSEResponse:
    def __init__(self, lines: list[str], content_type: str = "text/event-stream; charset=utf-8"):
        self._lines = [ln.encode("utf-8") for ln in lines]
        self.headers = {"Content-Type": content_type}

    def __iter__(self):
        return iter(self._lines)

    def read(self):
        return b"".join(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeJSONResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.headers = {"Content-Type": "application/json"}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


# ---------------------------------------------------------------------------
# 1. P0: 32768 max_tokens, ladder fallback, SSE 5 rules, error passthrough
# ---------------------------------------------------------------------------


def test_cap_max_tokens_reasoning_models():
    assert local_ai._cap_max_tokens("DeepSeek", "deepseek-v4-flash", 32768) == 32768
    assert local_ai._cap_max_tokens("DeepSeek", "deepseek-reasoner", 32768) == 32768
    assert local_ai._cap_max_tokens("DeepSeek", "deepseek-v4-flash", 65536) == 32768
    assert local_ai._cap_max_tokens("DeepSeek", "deepseek-chat", 32768) == 8192


def test_paper_ai_reasoning_requests_32768_and_clamps_65536():
    captured = {}

    class _FakeClient:
        settings = LLMSettings(
            api_key="sk-test-fake",
            base_url="https://api.deepseek.com",
            model="deepseek-v4-flash",
            review_model="deepseek-v4-flash",
            provider="DeepSeek",
            max_tokens=8192,
        )

        def chat(self, messages, **kwargs):
            captured.update(kwargs)
            return LLMReply(
                content='{"title":"t","target":{"count":1,"points":4,"minutes":10},"sections":[{"name":"s","type":"choice","points":4,"instruction":"","questions":[{"stem":"1+1=?","options":["1","2","3","4"],"answer":"B","explanation":"1+1=2"}]}]}',
                finish_reason="stop",
                prompt_tokens=10,
                completion_tokens=20,
                usage_known=True,
                served_model="deepseek-v4-flash",
            )

    with patch.object(paper_ai, "client", return_value=_FakeClient()):
        res = paper_ai.generate("出一套九年级数学压轴卷", subject_id="math")
    assert captured["reasoning"] is True
    assert captured["max_tokens"] == 32768
    assert res["used_reasoning"] is True

    # Configured > 65536 clamps to 65536
    fc2 = _FakeClient()
    fc2.settings = LLMSettings(
        api_key="sk-test-fake",
        base_url="https://api.deepseek.com",
        model="deepseek-v4-flash",
        review_model="deepseek-v4-flash",
        provider="DeepSeek",
        max_tokens=100000,
    )
    with patch.object(paper_ai, "client", return_value=fc2):
        paper_ai.generate("出一套九年级数学压轴卷", subject_id="math")
    assert captured["max_tokens"] == 65536


def test_paper_ai_empty_content_length_and_llm_error_passthrough():
    class _EmptyLenClient:
        settings = LLMSettings(
            api_key="sk-secret-value-12345",
            base_url="https://api.deepseek.com",
            model="deepseek-v4-flash",
            review_model="deepseek-v4-flash",
            provider="DeepSeek",
        )

        def chat(self, messages, **kwargs):
            return LLMReply(content="   ", finish_reason="length", prompt_tokens=1, completion_tokens=32768)

    with patch.object(paper_ai, "client", return_value=_EmptyLenClient()):
        with pytest.raises(HTTPException) as exc:
            paper_ai.generate("高一物理力学综合测试", subject_id="physics")
    assert exc.value.status_code == 502
    assert "深度思考耗尽了最大输出额度，未能输出试题正文" in str(exc.value.detail)

    class _ErrorClient:
        settings = _EmptyLenClient.settings

        def chat(self, messages, **kwargs):
            err = LLMError("DeepSeek 拒绝访问 sk-secret-value-12345")
            err.http_status = 403  # type: ignore[attr-defined]
            raise err

    with patch.object(paper_ai, "client", return_value=_ErrorClient()):
        with pytest.raises(HTTPException) as exc2:
            paper_ai.generate("高一物理力学综合测试", subject_id="physics")
    assert exc2.value.status_code == 502
    assert "403" in str(exc2.value.detail)
    assert "sk-secret-value-12345" not in str(exc2.value.detail)


def test_deepseek_sse_5_rules_and_json_compat():
    settings = LLMSettings(
        api_key="sk-test",
        base_url="https://api.deepseek.com",
        model="deepseek-v4-flash",
        review_model="deepseek-v4-flash",
        provider="DeepSeek",
    )
    client = DeepSeekClient(settings)
    seen_payloads = []

    def _open_sse(req, timeout):
        seen_payloads.append(json.loads(req.data.decode("utf-8")))
        return _FakeSSEResponse(
            [
                "\n",
                ": keep-alive\n",
                'data: {"model":"deepseek-v4-flash","choices":[{"delta":{"reasoning_content":"思考中..."}}]}\n',
                'data: {"choices":[{"delta":{"content":"{\\"ok\\":"},"finish_reason":null}]}\n',
                'data: {"choices":[{"delta":{"content":"true}"},"finish_reason":"stop"}]}\n',
                'data: {"choices":[],"usage":{"prompt_tokens":12,"completion_tokens":34,"total_tokens":46}}\n',
                "data: [DONE]\n",
            ]
        )

    client.open_request = _open_sse
    reply = client.chat([{"role": "user", "content": "hi"}], reasoning=True, max_tokens=32768)
    assert seen_payloads[0]["stream"] is True
    assert seen_payloads[0]["stream_options"] == {"include_usage": True}
    assert seen_payloads[0]["max_tokens"] == 32768
    assert seen_payloads[0]["thinking"] == {"type": "enabled"}
    assert seen_payloads[0]["reasoning_effort"] == "low"
    assert reply.content == '{"ok":true}'
    assert "思考中" not in reply.content
    assert reply.reasoning_chars == len("思考中...")
    assert reply.usage_known is True
    assert reply.prompt_tokens == 12
    assert reply.completion_tokens == 34
    assert reply.finish_reason == "stop"

    # Rule 4: truncated stream without [DONE] or finish_reason raises LLMError
    def _open_truncated(req, timeout):
        return _FakeSSEResponse(
            ['data: {"choices":[{"delta":{"content":"partial"}}]}\n']
        )

    client.open_request = _open_truncated
    with pytest.raises(LLMError, match="流式传输中断"):
        client.chat([{"role": "user", "content": "hi"}])

    # Rule 4b: in-stream error frame raises LLMError
    def _open_stream_err(req, timeout):
        return _FakeSSEResponse(['data: {"error":{"message":"boom"}}\n'])

    client.open_request = _open_stream_err
    with pytest.raises(LLMError, match="流式返回错误"):
        client.chat([{"role": "user", "content": "hi"}])

    # Rule 5: plain JSON response still works seamlessly
    def _open_json(req, timeout):
        return _FakeJSONResponse(
            {
                "model": "deepseek-v4-flash",
                "choices": [{"message": {"content": '{"a":1}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 6},
            }
        )

    client.open_request = _open_json
    jreply = client.chat([{"role": "user", "content": "hi"}])
    assert jreply.content == '{"a":1}'
    assert jreply.usage_known is True


def test_deepseek_400_stream_options_and_ladder_fallback():
    settings = LLMSettings(
        api_key="sk-test",
        base_url="https://api.deepseek.com",
        model="deepseek-v4-flash",
        review_model="deepseek-v4-flash",
        provider="DeepSeek",
    )
    client = DeepSeekClient(settings)
    seen = []

    def _open_ladder(req, timeout):
        payload = json.loads(req.data.decode("utf-8"))
        seen.append((payload.get("stream_options"), payload.get("max_tokens")))
        if "stream_options" in payload:
            raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, BytesIO(b""))
        if payload.get("max_tokens", 0) > 8192:
            raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, BytesIO(b""))
        return _FakeJSONResponse(
            {
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }
        )

    client.open_request = _open_ladder
    reply = client.chat([{"role": "user", "content": "hi"}], max_tokens=32768)
    assert reply.content == "ok"
    assert seen == [
        ({"include_usage": True}, 32768),
        (None, 32768),
        (None, 16384),
        (None, 8192),
    ]


# ---------------------------------------------------------------------------
# 2. P1: choice rebalancing (06 Q8, 07 Q2-Q6) + Fail-Closed guard
# ---------------------------------------------------------------------------


def test_stated_key_and_opt_ref_06_q8_and_07_q2_to_q6():
    # 06 Q8 original pattern ("A 项最贴切")
    assert print_rules.stated_key("全文围绕 Gonzalez 通过花园项目改变教学方式展开，A 项最贴切。") == "A"
    assert print_rules.stated_key("依法治国要求国家机关依法行使权力、公民依法维权，D正确；A以规代法、B程序违法、C违法排污均不符合法治要求。") == "D"
    assert print_rules.stated_key("A项正确，B项错误。") == "A"

    # Remap real patterns with a full cycle mapping A->B, B->C, C->D, D->A
    mapping = {"A": "B", "B": "C", "C": "D", "D": "A"}
    # 06 Q8
    out_q8 = print_rules._remap_explanation_letters(
        "全文围绕 Gonzalez 通过花园项目改变教学方式展开，A 项最贴切。",
        mapping,
    )
    assert "B 项最贴切" in out_q8

    # 07 Q2 (以/程/违)
    out_q2 = print_rules._remap_explanation_letters(
        "依法治国要求国家机关依法行使权力、公民依法维权，D正确；A以规代法、B程序违法、C违法排污均不符合法治要求。",
        mapping,
    )
    assert "A正确；B以规代法、C程序违法、D违法排污" in out_q2

    # 07 Q3 (A、D list before 时间)
    out_q3 = print_rules._remap_explanation_letters(
        "1861年俄国农奴制改革由沙皇自上而下推行，使俄国走上资本主义道路，但保留大量封建残余，B正确；日本明治维新是19世纪60年代末，C不符；A、D时间与性质不符。",
        mapping,
    )
    assert "C正确" in out_q3
    assert "D不符" in out_q3
    assert "B、A时间与性质不符" in out_q3

    # 07 Q4 (否/脱)
    out_q4 = print_rules._remap_explanation_letters(
        "传承优秀传统文化应结合实践、创新形式，A正确；B、C否定传统文化，D脱离实践。",
        mapping,
    )
    assert "B正确；C、D否定传统文化，A脱离实践。" in out_q4

    # 07 Q5 (left quote “)
    out_q5 = print_rules._remap_explanation_letters(
        "收入比由2.15∶1降至2.1∶1，说明差距缩小但未消除，B正确；C“完全消除”、A“超过”、D“不再增长”均与材料不符。",
        mapping,
    )
    assert "C正确；D“完全消除”、B“超过”、A“不再增长”" in out_q5

    # 07 Q6 (立)
    out_q6 = print_rules._remap_explanation_letters(
        "公民通过合理渠道提出建议，属于依法参与民主生活，D正确；B立法权属于立法机关，A、C错误。",
        mapping,
    )
    assert "A正确；C立法权属于立法机关，B、D错误。" in out_q6

    # Entity guard: A市/A国/A股 must NOT be remapped
    out_entity = print_rules._remap_explanation_letters("A市人口高于B市，故选C。", mapping)
    assert "A市" in out_entity
    assert "故选D" in out_entity


def test_balance_choices_fail_closed_on_unmatched_letter():
    orig_opts = ["选项1", "选项2", "选项3", "选项4"]
    orig_expl = "这里有个奇怪写法 X 无法确认，还有未识别的孤立字母 B 停留在句中（特殊场景）。"
    rows = [
        {"stem": "q1", "options": list(orig_opts), "answers": ["A"], "explanation": "A正确。"},
        {"stem": "q2", "options": list(orig_opts), "answers": ["A"], "explanation": orig_expl},
        {"stem": "q3", "options": list(orig_opts), "answers": ["A"], "explanation": "A正确。"},
        {"stem": "q4", "options": list(orig_opts), "answers": ["A"], "explanation": "A正确。"},
    ]
    # Give q2 an explanation containing an unmatched standalone letter separated from CJK rules
    rows[1]["explanation"] = "Compare A vs C."
    print_rules.balance_choices(rows)
    assert rows[1]["options"] == orig_opts
    assert rows[1]["answers"] == ["A"]
    assert rows[1]["explanation"] == "Compare A vs C."


# ---------------------------------------------------------------------------
# 3. P1: decimal / unit division malformed fractions (03 Q7, Q9)
# ---------------------------------------------------------------------------


def test_03_science_decimal_unit_division_no_malformed_fractions():
    q7 = "消耗电能W=300/3000 kW·h=0.1 kW·h；6min=0.1h，实际功率P=0.1kW·h/0.1h=1kW=1000W"
    q9 = "1.5V对应0.19A，R≈1.5/0.19Ω≈7.9Ω。"
    style = {"equations": True, "chemistry": False}

    out7 = render_word._native(q7, style)
    out9 = render_word._native(q9, style)
    assert r"\frac{h}{0}" not in out7
    assert "h/0" not in out7.replace("0.1kW·h/0.1h", "")
    assert r"\frac{5}{0}" not in out9
    assert "5/0" not in out9.replace("1.5/0.19Ω", "")
    assert r"\frac{300}{3000}" in out7
    assert r"\frac{1}{2}" in render_word._native("占 1/2 左右", style)
    assert r"\frac{1}{0}" not in render_word._native("1/0", style)

    assert normalize_option("h/0") == "h/0"
    assert normalize_option("5/0") == "5/0"
    assert normalize_option("1/01") == "1/01"
    assert normalize_option("1/2") == r"$\frac{1}{2}$"

    assert stack_legacy_fractions(r"0.1kW\cdot h/0.1h") == r"0.1kW\cdot h/0.1h"
    assert stack_legacy_fractions("0.1kW·h/0.1h") == "0.1kW·h/0.1h"


# ---------------------------------------------------------------------------
# 4. P1: Chinese mixed scoring (87->100), classical break punct, translation lines,
#         social Chinese essay lines, dangling_figure_ref (08 Q1)
# ---------------------------------------------------------------------------


def test_05_chinese_mixed_scoring_and_classical_break_and_translation_lines():
    raw_obj = {
        "title": "高一语文期中综合测试",
        "target": {"count": 10, "points": 100, "minutes": 90},
        "sections": [
            {
                "name": "现代文双材料论述类阅读",
                "type": "reading",
                "points": 3,
                "instruction": "",
                "passage": "材料一内容。\n\n材料二内容。",
                "questions": [
                    {"stem": "第1题", "options": ["甲", "乙", "丙", "丁"], "answer": "B", "explanation": "选乙"},
                    {"stem": "第2题", "options": ["甲", "乙", "丙", "丁"], "answer": "D", "explanation": "选丁"},
                    {"stem": "第3题", "options": ["甲", "乙", "丙", "丁"], "answer": "C", "explanation": "选丙"},
                    {
                        "stem": "简述理由。",
                        "answer": "要点①（2分）；要点②（2分）；要点③（2分）。",
                        "explanation": "采分点：要点①2分；要点②2分；要点③2分。合计6分。",
                    },
                    {
                        "stem": "概括分歧。",
                        "answer": "分歧要点①（2分）；分歧要点②（2分）；分歧要点③（2分）。",
                        "explanation": "采分点：一2分；二2分；三2分。合计6分。",
                    },
                ],
            },
            {
                "name": "文言文阅读",
                "type": "reading",
                "points": 3,
                "instruction": "",
                "passage": "衡乃拟班固《两都》作《二京赋》，因以讽谏。精思傅会，十年乃成。大将军邓骘奇其才。",
                "questions": [
                    {
                        "stem": "下列对文中画波浪线部分的断句，正确的一项是（注：原文“衡乃拟班固《两都》作《二京赋》因以讽谏精思傅会十年乃成”处需断句）",
                        "options": [
                            "衡乃拟班固《两都》作《二京赋》/因以讽谏/精思傅会/十年乃成",
                            "衡乃拟班固/《两都》作《二京赋》/因以讽谏精思/傅会十年乃成",
                            "衡乃拟班固《两都》/作《二京赋》因以/讽谏精思傅会/十年乃成",
                            "衡乃拟/班固《两都》作《二京赋》/因以讽谏/精思傅会十年/乃成",
                        ],
                        "answer": "A",
                        "explanation": "按句意断开。",
                    },
                    {"stem": "词解", "options": ["一", "二", "三", "四"], "answer": "C", "explanation": "选三"},
                    {"stem": "概括", "options": ["一", "二", "三", "四"], "answer": "D", "explanation": "选四"},
                    {
                        "stem": "把文中画横线的句子翻译成现代汉语。",
                        "answer": "（1）句一（5分）；（2）句二（5分）",
                        "explanation": "（1）合计5分。\n（2）合计5分。",
                    },
                ],
            },
            {
                "name": "思辨材料作文",
                "type": "writing",
                "points": 60,
                "instruction": "",
                "questions": [
                    {
                        "stem": "请写一篇不少于800字的议论文。",
                        "answer": "略。",
                        "explanation": "评分参考。",
                        "rubric": ["立意（20分）", "论证（20分）", "语言（15分）", "书写（5分）"],
                    }
                ],
            },
        ],
    }
    res = structured.unpack(json.dumps(raw_obj, ensure_ascii=False))
    text = res["text"]
    assert "分值：6" in text
    assert "分值：10" in text
    # Target 100 must be reached (87 + 3 + 3 + 7 = 100), so no mismatch warning!
    assert "目标为 100 分" not in (res.get("warning") or "")
    # Classical break punctuation stripped from passage
    assert "衡乃拟班固《两都》作《二京赋》因以讽谏精思傅会十年乃成" in text
    assert "（注：原文" not in text

    # Translation question inside reading section produces answer lines
    kind, rows = print_rules.answer_area(
        {"stem": "把文中画横线的句子翻译成现代汉语。", "options": [], "points_value": 10},
        "reading",
        {"compact": False},
    )
    assert kind == "lines"
    assert rows >= 6

    # Social 200字 essay lines (ceil(200/25)+2 == 10) vs English 200 words (16)
    s_kind, s_rows = print_rules.answer_area(
        {"stem": "请写一篇不少于200字的观点论述小论文。", "options": [], "points_value": 12},
        "writing",
        {"numbered_paragraphs": False, "writing_lines": 10},
    )
    assert s_kind == "lines"
    assert 10 <= s_rows <= 11

    e_kind, e_rows = print_rules.answer_area(
        {"stem": "Write an essay of about 200 words.", "options": [], "points_value": 15},
        "writing",
        {"numbered_paragraphs": False, "writing_lines": 10},
    )
    assert e_kind == "lines"
    assert e_rows == 16


def test_draft_check_dangling_figure_ref_and_classical_punctuation_leak():
    doc = {
        "schema_version": "1.0",
        "meta": {"id": "p1", "title": "测试卷"},
        "sections": [
            {
                "id": "s1",
                "title": "选择",
                "section_type": "choice",
                "score_each": 3,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q1",
                                "qtype": "choice",
                                "stem": "下图为某大陆西岸（30°N附近）及邻近海域的洋流与气压带分布示意图。若该海域洋流为寒流，则其对沿岸气候的主要影响是",
                                "options": [{"key": "A", "text": "降温减湿"}, {"key": "B", "text": "增温增湿"}],
                                "answers": ["A"],
                                "media": [],
                            }
                        ],
                    }
                ],
            },
            {
                "id": "s2",
                "title": "文言文阅读",
                "section_type": "reading",
                "score_each": 3,
                "groups": [
                    {
                        "id": "g2",
                        "passage_body": "衡乃拟班固《两都》作《二京赋》，因以讽谏。精思傅会，十年乃成。",
                        "media": [],
                        "questions": [
                            {
                                "id": "q2",
                                "qtype": "choice",
                                "stem": "下列对文中画波浪线部分的断句，正确的一项是",
                                "options": [
                                    {"key": "A", "text": "衡乃拟班固《两都》作《二京赋》/因以讽谏/精思傅会/十年乃成"},
                                    {"key": "B", "text": "衡乃拟班固/《两都》作《二京赋》/因以讽谏精思/傅会十年乃成"},
                                ],
                                "answers": ["A"],
                                "media": [],
                            }
                        ],
                    }
                ],
            },
        ],
    }
    report = draft_check.check_paper(doc)
    codes = {i["code"] for i in report["warnings"]}
    assert "dangling_figure_ref" in codes
    assert "classical_punctuation_leak" in codes


# ---------------------------------------------------------------------------
# 5. Tiered humanities reasoning routing
# ---------------------------------------------------------------------------


def test_tiered_humanities_reasoning_routing():
    # Geography physical/exam/comprehensive -> True
    assert paper_ai.needs_reasoning("geography", "高一自然地理选考综合测试", "generate") is True
    assert paper_ai.needs_reasoning("general", "学科：地理\n高中自然地理期末试卷", "generate") is True
    assert paper_ai.needs_reasoning("geography", "地理随堂小测", "generate") is False

    # Hard large Chinese / Social -> True
    assert paper_ai.needs_reasoning("chinese", "高一语文期中综合测试，满分100分，时长90分钟", "generate") is True
    assert paper_ai.needs_reasoning("zj_social", "九年级社会跨时空双材料综合测试，总分80分", "generate") is True
    assert paper_ai.needs_reasoning("chinese", "学科：语文\n高考现代文阅读压轴卷", "generate") is True

    # Small quiz / dictation -> False
    assert paper_ai.needs_reasoning("chinese", "古诗文默写小测", "generate") is False
    assert paper_ai.needs_reasoning("zj_social", "七年级历史随堂小练", "generate") is False

    # English: complex/large exam enables reasoning by complexity; small quiz stays False (Attempt 12)
    assert paper_ai.needs_reasoning("english", "高一英语高考级综合测试，满分150分，时长120分钟", "generate") is True
    assert paper_ai.needs_reasoning("general", "学科：英语\n高三高考模拟卷", "generate") is True
    assert paper_ai.needs_reasoning("english", "八年级英语随堂小测，5道填空", "generate") is False


# ---------------------------------------------------------------------------
# 6. Wave 1b P0: \odot / geometry symbols + multi-choice answer keys
# ---------------------------------------------------------------------------


def test_geometry_symbols_math_check_omml_and_typst():
    from docx import Document
    from backend.math_omml import append_equation
    from tutoros_typst.compiler import escaper

    samples = [r"\odot O", r"\bigcirc", r"\square ABCD", r"\Box ABCD", r"a \mid b"]
    for expr in samples:
        assert draft_check.check_math_syntax(f"${expr}$") == [], f"blocked: {expr}"
        w: list[str] = []
        compiled = escaper.compile_math(expr, "latex", warnings=w)
        assert not w, f"typst compile_math warned for {expr}: {w}"
        assert "#raw(" not in compiled, f"fell back to raw for {expr}: {compiled}"
        assert "dot.circle" not in compiled, f"incompatible Typst symbol for {expr}: {compiled}"

    # Verify OMML renders \odot as ⊙ (and \square, \Box, \mid as Unicode symbols)
    doc = Document()
    para = doc.add_paragraph()
    append_equation(para, r"\odot O, \square ABCD, \Box E, a \mid b")
    xml = para._element.xml
    assert "⊙" in xml
    assert "□" in xml
    assert "∣" in xml

    # Verify actual Typst PDF compilation if typst is installed
    try:
        import typst
    except ImportError:
        typst = None
    if typst is not None:
        for expr in samples:
            compiled = escaper.compile_math(expr, "latex")
            pdf_bytes = typst.compile(f"${compiled}$".encode("utf-8"))
            assert pdf_bytes.startswith(b"%PDF-"), f"invalid PDF for {expr}"


@pytest.mark.parametrize(
    "ans,expected_valid",
    [
        ("ABC", True),
        ("ABD", True),
        ("A,B,C", True),
        ("A、C", True),
        ("A C", True),
        ("A，B", True),
        ("ABCD", True),
        ("B", True),
        ("AE", False),
        ("AA", False),
        ("ABA", False),
        ("E", False),
        ("", False),
        ("   ", False),
    ],
)
def test_multi_choice_answer_key_validation(ans: str, expected_valid: bool):
    doc = {
        "schema_version": "1.0",
        "meta": {"id": "p_mc", "title": "多选题校验测试", "subject_id": "physics", "revision": 1},
        "sections": [
            {
                "id": "s1",
                "title": "多选题",
                "section_type": "choice",
                "score_each": 4,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q1",
                                "qtype": "choice",
                                "stem": "关于受力分析，下列说法正确的是",
                                "options": [
                                    {"key": "A", "text": "选项一"},
                                    {"key": "B", "text": "选项二"},
                                    {"key": "C", "text": "选项三"},
                                    {"key": "D", "text": "选项四"},
                                ],
                                "answers": [ans],
                                "media": [],
                            }
                        ],
                    }
                ],
            }
        ],
    }
    report = draft_check.check_paper(doc)
    err_codes = {e["code"] for e in report["errors"]}
    if expected_valid:
        assert "invalid_answer_key" not in err_codes, f"unexpected error for {ans!r}: {report['errors']}"
    else:
        assert "invalid_answer_key" in err_codes, f"expected invalid_answer_key for {ans!r}, got {report['errors']}"


# ---------------------------------------------------------------------------
# 7. Wave 1c: bare "如图，" dangling ref, failed diagram prefix cleanup,
#             math-aware '|' split in rubric / header / blank widths
# ---------------------------------------------------------------------------


def test_dangling_figure_ref_bare_ru_tu_comma():
    doc = {
        "schema_version": "1.0",
        "meta": {"id": "p_rt", "title": "几何测试"},
        "sections": [
            {
                "id": "s1",
                "title": "解答题",
                "section_type": "solution",
                "score_each": 8,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q1",
                                "qtype": "solution",
                                "stem": "如图，在 Rt△ABC 中，∠C=90°，求 AB 的长。",
                                "options": [],
                                "answers": ["5"],
                                "media": [],
                            },
                            {
                                "id": "q2",
                                "qtype": "solution",
                                "stem": "小明去如图书馆一样安静的阅览室复习。",
                                "options": [],
                                "answers": ["略"],
                                "media": [],
                            },
                        ],
                    }
                ],
            }
        ],
    }
    report = draft_check.check_paper(doc)
    dangling_ids = {i["entity_id"] for i in report["warnings"] if i["code"] == "dangling_figure_ref"}
    assert "q1" in dangling_ids
    assert "q2" not in dangling_ids


def test_unpack_strips_leading_ru_tu_when_diagram_render_fails():
    raw_obj = {
        "title": "几何微修测试",
        "target": {"count": 1, "points": 8, "minutes": 15},
        "sections": [
            {
                "name": "解答题",
                "type": "solution",
                "points": 8,
                "instruction": "",
                "questions": [
                    {
                        "stem": "如图，在 Rt△ABC 中，∠C=90°，AC=3，BC=4，求 AB 的长。",
                        "answer": "5",
                        "explanation": "勾股定理得 AB=5。",
                        "diagram": {"kind": "invalid_kind_for_test"},
                    }
                ],
            }
        ],
    }
    res = structured.unpack(json.dumps(raw_obj, ensure_ascii=False))
    assert "如图，" not in res["text"]
    assert "1. 在 Rt△ABC 中，∠C=90°，AC=3，BC=4，求 AB 的长。" in res["text"]
    assert res.get("warnings")


def test_unpack_keeps_leading_ru_tu_when_shared_section_diagram_exists():
    raw_obj = {
        "title": "几何共享图测试",
        "target": {"count": 1, "points": 8, "minutes": 15},
        "sections": [
            {
                "name": "解答题",
                "type": "solution",
                "points": 8,
                "instruction": "",
                "diagram": {"kind": "valid_sec_diag"},
                "questions": [
                    {
                        "stem": "如图，在 Rt△ABC 中，∠C=90°，AC=3，BC=4，求 AB 的长。",
                        "answer": "5",
                        "explanation": "勾股定理得 AB=5。",
                        "diagram": {"kind": "invalid_q_diag"},
                    }
                ],
            }
        ],
    }

    def _fake_render(raw_spec, **kwargs):
        if isinstance(raw_spec, dict) and raw_spec.get("kind") == "valid_sec_diag":
            return [("a" * 64, "大题共享图")], []
        return [], ["配图渲染失败"]

    with patch.object(structured, "_try_render_diagram", side_effect=_fake_render):
        res = structured.unpack(json.dumps(raw_obj, ensure_ascii=False))
    assert "1. 如图，在 Rt△ABC 中" in res["text"]
    assert "图：" + "a" * 64 in res["text"]


def test_rubric_and_material_math_aware_pipe_split():
    from backend import text_parser, to_material

    draft = (
        "标题：二次函数综合\n"
        "大题：含 $|x|$ 的解答题 | solution | 5\n"
        "1. 求点 P 的坐标。\n"
        "答案：$|y_P|=4$ | $(2,4)$\n"
        "解析：由面积得 $|y_P|=4$。\n"
        "评分：由面积得 $|y_P|=4$（2分）| 联立求得坐标（3分）\n"
    )
    parsed = text_parser.parse_paste_text(draft)
    sec = parsed["draft"]["sections"][0]
    assert sec["title"] == "含 $|x|$ 的解答题"
    assert sec["section_type"] == "solution"
    assert sec["score_each"] == 5

    q = sec["groups"][0]["questions"][0]
    assert q["rubric"] == ["由面积得 $|y_P|=4$（2分）", "联立求得坐标（3分）"]
    for item in q["rubric"]:
        assert item.count("$") % 2 == 0, f"unbalanced $ in rubric item: {item!r}"

    mat = to_material.to_material(parsed["draft"], audience="teacher")
    steps = mat["paper"]["sections"][0]["groups"][0]["questions"][0]["payload"]["rubric"]["methods"][0]["steps"]
    assert len(steps) == 2
    assert steps[0]["criterion"] == "由面积得 $|y_P|=4$（2分）"
    assert steps[1]["criterion"] == "联立求得坐标（3分）"
    assert steps[0]["points"] == 2
    assert steps[1]["points"] == 3
    for step in steps:
        assert step["criterion"].count("$") % 2 == 0

    widths = to_material._blank_widths_for_question(
        {"options": [], "answers": ["$|y_P|=4$|$(2,4)$"]},
        uniform_width=12,
    )
    assert len(widths) == 2

    # structured._parse_rubric_items also preserves $|y_P|=4$
    items = structured._parse_rubric_items("由面积得 $|y_P|=4$（2分）| 联立求得坐标（3分）")
    assert items == ["由面积得 $|y_P|=4$（2分）", "联立求得坐标（3分）"]


# ---------------------------------------------------------------------------
# 7. Muse V1.0 final 3 layout/diagram fixes
# ---------------------------------------------------------------------------


def test_typst_answer_line_gap_and_figure_caption_keep_together():
    from tutoros_typst.ast import schema as s
    from tutoros_typst.compiler.ast_compiler import ASTToTypstCompiler

    ast = s.UniversalRenderAST(
        document_id="test_doc",
        header=s.DocumentHeader(title="测试卷", subject="地理", integrated_header=True),
        sections=[
            s.SectionBlock(
                number="一",
                title="综合题",
                children=[
                    s.ParagraphBlock(
                        print_role="Passage",
                        inlines=[s.TextRun(text="图1　某流域年径流量变化（模拟数据）")],
                    ),
                    s.ParagraphBlock(
                        print_role="Stem",
                        align="center",
                        inlines=[s.InlineImage(asset_path="img0.png", alt_text="柱状图", max_width_mm=80, max_height_mm=50)],
                    ),
                    s.ParagraphBlock(print_role="Line", keep_next=True, inlines=[]),
                    s.ParagraphBlock(print_role="Line", keep_next=False, inlines=[]),
                    s.ParagraphBlock(print_role="Stem", keep_next=True, inlines=[s.TextRun(text="9. 综合三则材料回答问题。")]),
                    s.ParagraphBlock(print_role="Line", keep_next=False, inlines=[]),
                ],
            )
        ],
    )
    compiled = ASTToTypstCompiler().compile(ast, s.RenderProfile(mode="student_exam", paper="a4", columns=1)).typst_code
    # Figure caption + image wrapped together in a single unbreakable block
    assert '#block(width: 100%, breakable: false)[#block(' in compiled
    assert '图1　某流域年径流量变化（模拟数据）' in compiled
    # Trailing answer-line block adds below gap before next question stem
    assert 'above: 0pt, below: 8pt, breakable: false' in compiled


def test_given_right_triangle_enforces_orthogonal_geometry_and_mark():
    from backend.diagrams import sanitize_diagram_contract

    stem_given = "在 Rt△ABC 中，∠C=90°，AC=6，BC=8，点 D 是边 AB 上一动点。"
    bad_acute = {"kind": "triangle", "points": [[0, 0], [8, 0], [3, 5]], "labels": ["A", "B", "C"]}
    fixed = sanitize_diagram_contract(bad_acute, stem=stem_given)
    assert fixed["right_angle"] == "C"
    assert fixed["points"] == [[6.0, 0.0], [0.0, 8.0], [0.0, 0.0]]

    # Proof-only right angle must NOT be leaked or auto-marked
    stem_proof = "在 △ABC 中，点 D 在 AB 上，求证：∠ACB=90°。"
    proof_spec = {"kind": "triangle", "points": [[0, 0], [8, 0], [3, 5]], "labels": ["A", "B", "C"]}
    cleaned = sanitize_diagram_contract(proof_spec, stem=stem_proof)
    assert "right_angle" not in cleaned
    assert cleaned["points"] == [[0, 0], [8, 0], [3, 5]]


def test_parabola_coordinate_ask_hides_student_figure_or_ticks():
    from backend.diagrams import build_split_diagram_specs, sanitize_diagram_contract, stem_asks_intercepts_without_figure

    stem_no_fig = (
        "已知抛物线 $y=x^2-2x-3$ 与 x 轴交于 A、B 两点（A 在 B 左侧），与 y 轴交于点 C。\n"
        "(1) 求 A、B、C 三点的坐标及抛物线的顶点 D 的坐标；"
    )
    spec = {"kind": "function", "expressions": ["x**2 - 2*x - 3"], "x_range": [-3, 5], "y_range": [-5, 5]}
    assert stem_asks_intercepts_without_figure(stem_no_fig) is True
    stu, tea, _ = build_split_diagram_specs(spec, stem=stem_no_fig)
    assert stu is None
    assert tea is not None and tea["hide_ticks"] is False

    # Even if stem says "如图", asking for coordinates must still hide ticks/grid/intercepts on student diagram
    stem_with_fig = "如图，抛物线 $y=x^2-2x-3$ 与 x 轴交于 A、B 两点，求 A、B、C 三点的坐标。"
    san = sanitize_diagram_contract(spec, stem=stem_with_fig)
    assert san["hide_ticks"] is True
    assert san["grid"] is False
    assert san["mark_intercepts"] is False
