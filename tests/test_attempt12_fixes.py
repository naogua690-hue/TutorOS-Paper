"""Attempt 12 regression tests: Track 1 code hard-defect zeroing (Python side)."""
from __future__ import annotations

import io
import json
from types import SimpleNamespace
from unittest.mock import patch

from docx import Document

from backend import draft_check, paper_ai, print_rules, stem_verifier, structured
from backend.local_ai import DeepSeekClient, LLMReply, LLMSettings
from backend.render_word import render_word_bytes
from backend.text_parser import parse_paste_text
from backend.to_material import to_material


def _docx_styles_and_texts(docx_bytes: bytes) -> list[tuple[str, str]]:
    doc = Document(io.BytesIO(docx_bytes))
    return [(p.style.name if p.style else "", p.text) for p in doc.paragraphs]


# ---------------------------------------------------------------------------
# 1. Dual answer area + isolated '解：' suppression (without hurting open Qs)
# ---------------------------------------------------------------------------


def test_dual_answer_area_pure_inline_blank_gets_zero_lines_and_no_working():
    sci = print_rules.print_profile("zj_science")
    # Pure inline-blank subparts inside short_answer (实验探究题) -> ("none", 0)
    q_pure_blanks = {
        "section_title": "实验探究题",
        "stem": "小明利用凸透镜探究成像规律：",
        "points_value": 10,
        "payload": {
            "subparts": [
                {"text": "（1）实验中应选用____（选填“较薄”或“较厚”）的玻璃板。", "points": 3},
                {"text": "（2）当物体距凸透镜 20 cm 时，光屏上成倒立、____的实像。", "points": 3},
                {"text": "（3）移动光屏始终找不到清晰的像，可能的原因是____。", "points": 4},
            ]
        },
    }
    assert print_rules.answer_area(q_pure_blanks, "short_answer", sci) == ("none", 0)
    assert print_rules.answer_area(q_pure_blanks, "solution", sci) == ("none", 0)
    assert print_rules.part_lines(q_pure_blanks["payload"]["subparts"], 6) == [0, 0, 0]

    # Single-stem pure inline blank inside solution/short_answer -> ("none", 0)
    q_single_blank = {
        "section_title": "综合应用题",
        "stem": "声音在 15℃ 空气中的传播速度约为____m/s。",
        "points_value": 4,
    }
    assert print_rules.answer_area(q_single_blank, "solution", sci) == ("none", 0)


def test_mixed_subparts_allocates_lines_only_to_open_subpart_and_gates_working_prefix():
    raw = (
        "标题：八上科学实验与计算混合卷\n"
        "大题：一、实验探究题 | 简答题 | 10\n"
        "1. 某同学探究平面镜成像特点：\n"
        "(1) 实验中应选用____（选填“较薄”或“较厚”）的玻璃板。（3分）\n"
        "(2) 蜡烛靠近玻璃板时，像的大小____（选填“变大”“不变”或“变小”）。（3分）\n"
        "(3) 请分析用玻璃板代替平面镜的主要原因。（4分）\n"
        "答案：较薄 | 不变 | 便于确定像的位置\n"
        "解析：平面镜成像实验。\n"
        "大题：二、综合应用题 | 解答题 | 10\n"
        "2. 一块质量为 2 kg 的砖块平放在水平地面上，底面积为 0.02 m²（g=10 N/kg）：\n"
        "(1) 砖块对地面的压力方向竖直____。（2分）\n"
        "(2) 请说明为什么增大受力面积可以减小压强。（3分）\n"
        "(3) 求砖块对水平地面的压强大小。（5分）\n"
        "答案：向下 | 压力一定时受力面积越大压强越小 | 1000 Pa\n"
        "解析：p=F/S。\n"
    )
    parsed = parse_paste_text(raw, subject_id="zj_science")
    doc = parsed["draft"]
    doc["meta"].update(id="sci_mixed", revision=1, version_digest="1" * 64, updated_at="2026-12-25T00:00:00Z")

    # Subparts must be preserved by parser
    q1 = doc["sections"][0]["groups"][0]["questions"][0]
    q2 = doc["sections"][1]["groups"][0]["questions"][0]
    assert len(q1["subparts"]) == 3
    assert len(q2["subparts"]) == 3

    mat = to_material(doc, audience="student")
    docx_bytes = render_word_bytes(mat, "student")
    items = _docx_styles_and_texts(docx_bytes)

    # Locate subparts and verify spacing paragraphs right after each subpart
    part_indices = [idx for idx, (st, _) in enumerate(items) if st == "TOSPart"]
    assert len(part_indices) == 6

    # Q1(1) & Q1(2) are inline-blank-only -> NO TOSLine / TOSWorking between Q1(1)->Q1(2) and Q1(2)->Q1(3)
    between_q1_1_2 = [st for st, _ in items[part_indices[0] + 1 : part_indices[1]]]
    between_q1_2_3 = [st for st, _ in items[part_indices[1] + 1 : part_indices[2]]]
    assert "TOSLine" not in between_q1_1_2 and "TOSWorking" not in between_q1_1_2
    assert "TOSLine" not in between_q1_2_3 and "TOSWorking" not in between_q1_2_3

    # Q1(3) is open qualitative explanation in 实验探究题 -> HAS TOSLine, NO '解：' / TOSWorking
    after_q1_3 = items[part_indices[2] + 1 : part_indices[3]]
    assert any(st == "TOSLine" for st, _ in after_q1_3)
    assert not any(st == "TOSWorking" or "解：" in txt for st, txt in after_q1_3)

    # Q2(1) is inline-blank-only -> NO lines
    between_q2_1_2 = [st for st, _ in items[part_indices[3] + 1 : part_indices[4]]]
    assert "TOSLine" not in between_q2_1_2 and "TOSWorking" not in between_q2_1_2

    # Q2(2) is qualitative explanation -> TOSLine, NO '解：'
    between_q2_2_3 = items[part_indices[4] + 1 : part_indices[5]]
    assert any(st == "TOSLine" for st, _ in between_q2_2_3)
    assert not any(st == "TOSWorking" or "解：" in txt for st, txt in between_q2_2_3)

    # Q2(3) is quantitative calculation -> TOSWorking with '解：'
    after_q2_3 = items[part_indices[5] + 1 :]
    assert any(st == "TOSWorking" and "解：" in txt for st, txt in after_q2_3)


# ---------------------------------------------------------------------------
# 2. Canonical options dedup + answer/explanation remap + Fail-Closed conflict
# ---------------------------------------------------------------------------


def test_canonical_options_auto_dedup_and_remap():
    # Case A: identical options embedded in stem AND options array (plus balance_choices running)
    payload = {
        "target": {"count": 2, "points": 6, "minutes": 10},
        "title": "语文基础练习",
        "sections": [
            {
                "name": "选择题",
                "type": "choice",
                "points": 3,
                "instruction": "选出正确的一项。",
                "questions": [
                    {
                        "stem": "下列读音完全正确的一项是（ ）\nA. 纤维/纤细\nB. 模样/模仿\nC. 载重/记载\nD. 恶劣/厌恶",
                        "options": ["纤维/纤细", "模样/模仿", "载重/记载", "恶劣/厌恶"],
                        "answer": "A",
                        "explanation": "A项读音正确，其余均有误，故选A。",
                    },
                    {
                        "stem": "下列词语书写完全正确的一项是（ ）",
                        "options": ["按部就班", "再接再厉", "再接再厉", "一筹莫展", "川流不息"],
                        "answer": "E",
                        "explanation": "E项书写无误，故选E。",
                    },
                ],
            }
        ],
    }
    res = structured.unpack(json.dumps(payload, ensure_ascii=False))
    parsed = parse_paste_text(res["text"], subject_id="chinese")
    qs = [q for g in parsed["draft"]["sections"][0]["groups"] for q in g["questions"]]
    assert len(qs) == 2
    # Q1: no embedded options left in stem, exactly 4 clean options, no unparsed duplicate options
    assert "A." not in qs[0]["stem"]
    assert len(qs[0]["options"]) == 4
    assert not parsed["draft"]["unparsed_blocks"]
    # Q2: 5 options with duplicate '再接再厉' auto-deduped to 4 options; '川流不息' answer & explanation remapped
    assert len(qs[1]["options"]) == 4
    ans_key = qs[1]["answers"][0]
    ans_opt = next(o for o in qs[1]["options"] if o["key"] == ans_key)
    assert ans_opt["text"] == "川流不息"
    assert f"故选{ans_key}" in qs[1]["explanation"]


def test_conflicting_options_fail_closed_p0():
    # Stem embeds C/D that SUBSTANTIVELY conflict with options array -> MUST Fail-Closed P0!
    payload = {
        "target": {"count": 1, "points": 3, "minutes": 5},
        "title": "选项冲突拦截测试",
        "sections": [
            {
                "name": "选择题",
                "type": "choice",
                "points": 3,
                "instruction": "选出正确的一项。",
                "questions": [
                    {
                        "stem": "下列句子没有语病的一项是（ ）\nA. 句子甲\nB. 句子乙\nC. 句子丙（旧版）\nD. 句子丁（旧版）",
                        "options": ["句子甲", "句子乙", "句子丙（新版冲突）", "句子丁（新版冲突）"],
                        "answer": "C",
                        "explanation": "C项无语病。",
                    }
                ],
            }
        ],
    }
    res = structured.unpack(json.dumps(payload, ensure_ascii=False))
    assert any("[P0]" in w and "冲突" in w for w in res.get("warnings", []))

    parsed = parse_paste_text(res["text"], subject_id="chinese")
    assert any(w["code"] == "option_conflict" for w in parsed["warnings"])
    assert any("冲突选项" in ub["reason"] for ub in parsed["draft"]["unparsed_blocks"])

    gate = stem_verifier.verify_deterministic_gates(parsed["draft"])
    assert gate["passed"] is False
    assert any(i["severity"] == "P0" and i["code"] == "option_conflict" for i in gate["issues"])

    dc = draft_check.check_paper(parsed["draft"])
    assert any(e["code"] == "option_conflict" for e in dc["errors"])


def test_unpack_preserves_subparts_without_flattening():
    payload = {
        "target": {"count": 2, "points": 16, "minutes": 20},
        "title": "多小问结构保留测试",
        "sections": [
            {
                "name": "实验探究题",
                "type": "short_answer",
                "points": 8,
                "instruction": "回答下列问题。",
                "questions": [
                    {
                        "stem": "探究声音传播的条件：",
                        "subparts": [
                            {"stem": "（1）逐渐抽出罩内空气，听到的铃声逐渐____。", "points": 3},
                            {"stem": "（2）由此推理真空中____传声。", "points": 5},
                        ],
                        "answer": "变小 | 不能",
                        "explanation": "声音传播需要介质。",
                    },
                    {
                        "stem": "某同学研究二力平衡：\n(1) 实验中选择轻质卡片的目的是____。\n(2) 将卡片扭转一个角度后释放，观察现象。",
                        "answer": "忽略卡片重力影响 | 卡片不能平衡会转回原位置",
                        "explanation": "二力平衡需在同一直线上。",
                    },
                ],
            }
        ],
    }
    res = structured.unpack(json.dumps(payload, ensure_ascii=False))
    parsed = parse_paste_text(res["text"], subject_id="zj_science")
    qs = [q for g in parsed["draft"]["sections"][0]["groups"] for q in g["questions"]]
    assert len(qs[0]["subparts"]) == 2
    assert len(qs[1]["subparts"]) == 2
    assert "逐渐抽出罩内空气" in qs[0]["subparts"][0]["stem"]
    assert "轻质卡片" in qs[1]["subparts"][0]["stem"]


# ---------------------------------------------------------------------------
# 3. Ghost figure / ghost table single-question P0 gate + negation + subject split
# ---------------------------------------------------------------------------


def test_ghost_table_and_figure_single_question_gate_and_negation():
    doc = {
        "schema_version": "1.0",
        "meta": {"id": "p_ghost", "title": "测试卷", "subject_id": "zj_science"},
        "sections": [
            {
                "id": "s1",
                "title": "简答题",
                "section_type": "short_answer",
                "score_each": 5,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "",
                        "media": [],
                        "questions": [
                            {
                                "id": "q_ok_md_table",
                                "qtype": "short_answer",
                                "stem": "按表中条件求物体运动速度：\n| 时间/s | 路程/m |\n| --- | --- |\n| 2 | 10 |\n| 4 | 20 |",
                                "options": [],
                                "answers": ["5 m/s"],
                                "subparts": [],
                                "media": [],
                            },
                            {
                                "id": "q_ghost_table",
                                "qtype": "short_answer",
                                "stem": "如下表所示为某实验记录数据，请据表计算平均速度。",
                                "options": [],
                                "answers": ["5 m/s"],
                                "subparts": [],
                                "media": [],
                            },
                            {
                                "id": "q_negation_ok",
                                "qtype": "short_answer",
                                "stem": "本题纯文字描述无须配图，也不需要配表，若如图所示模型简化为质点，求受力大小。",
                                "options": [],
                                "answers": ["10 N"],
                                "subparts": [],
                                "media": [],
                            },
                            {
                                "id": "q_media_table_ok",
                                "qtype": "short_answer",
                                "stem": "根据下表数据写出结论。",
                                "options": [],
                                "answers": ["正比"],
                                "subparts": [],
                                "media": [{"type": "table", "rows": [["次数", "数值"], ["1", "2"]]}],
                            },
                        ],
                    }
                ],
            }
        ],
        "unparsed_blocks": [],
    }
    gate = stem_verifier.verify_deterministic_gates(doc)
    p0_issues = [i for i in gate["issues"] if i["severity"] == "P0"]
    assert len(p0_issues) == 1
    assert p0_issues[0]["code"] == "missing_table"
    assert p0_issues[0]["question_id"] == "q_ghost_table"
    assert gate["summary"]["unready_question_ids"] == ["q_ghost_table"]


def test_humanities_vs_stem_gate_split():
    eng_doc = {
        "schema_version": "1.0",
        "meta": {"id": "p_eng", "title": "八上英语卷", "subject_id": "english"},
        "sections": [
            {
                "id": "s1",
                "title": "阅读理解",
                "section_type": "reading",
                "score_each": 2,
                "groups": [
                    {
                        "id": "g1",
                        "passage_body": "The museum ticket costs $5 for students. Open daily.",
                        "media": [],
                        "questions": [
                            {
                                "id": "q1",
                                "qtype": "short_answer",
                                "stem": "How much is the ticket? (Hint: check the $5 sign and solve equation x=1 in story? 解方程 x+1=3)",
                                "options": [],
                                "answers": ["Five dollars"],
                                "subparts": [],
                                "media": [],
                            }
                        ],
                    }
                ],
            }
        ],
        "unparsed_blocks": [],
    }
    # Humanities draft_check must NOT false-alarm on plain currency '$5'
    dc = draft_check.check_paper(eng_doc)
    assert not any(e["code"] == "broken_math" for e in dc["errors"])
    # Humanities stem_verifier must skip equation solver gate
    gate = stem_verifier.verify_deterministic_gates(eng_doc)
    assert gate["summary"]["gate_profile"] == "humanities"
    assert not any(i["code"] == "math_answer_contradiction" for i in gate["issues"])


# ---------------------------------------------------------------------------
# 4. DeepSeek thinking mode by complexity + reasoning_override + reasoning_chars
# ---------------------------------------------------------------------------


def test_deepseek_thinking_complexity_override_and_reasoning_chars():
    big_en_prompt = (
        "【一、本次命题规格】\n学科：英语 ｜ 年级：八年级上 ｜ 地区：浙江\n"
        "【二、锁定卷面结构（必须逐项出齐）】\n"
        "目标总量：61 小题，100 分\n"
        "1. 阅读理解 | type=reading | 共 15 小题 | 共 30 分\n"
        "2. 任务型阅读 | type=task_reading | 共 5 小题 | 共 10 分\n"
        "3. 完形填空 | type=cloze | 共 15 小题 | 共 15 分\n"
    )
    assert paper_ai.needs_reasoning("english", big_en_prompt, "generate") is True
    assert paper_ai.needs_reasoning("english", "八年级英语随堂小测，出5道填空题", "generate") is False

    captured: list[dict] = []

    class _FakeClient:
        settings = LLMSettings(api_key="sk-test", model="deepseek-chat", provider="DeepSeek")

        def chat(self, messages, **kwargs):
            captured.append(kwargs)
            rc = 1234 if kwargs.get("reasoning") else 0
            return LLMReply(
                content=json.dumps(
                    {
                        "target": {"count": 1, "points": 2, "minutes": 5},
                        "title": "英语测试",
                        "sections": [
                            {
                                "name": "填空题",
                                "type": "fill",
                                "points": 2,
                                "instruction": "填空。",
                                "questions": [{"stem": "He ____ (go) home.", "answer": "went", "explanation": "过去时"}],
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                finish_reason="stop",
                prompt_tokens=100,
                completion_tokens=80,
                usage_known=True,
                served_model="deepseek-chat",
                reasoning_chars=rc,
            )

    with patch.object(paper_ai, "client", return_value=_FakeClient()):
        r_off = paper_ai.generate(big_en_prompt, subject_id="english", authoring_v2=True, reasoning_override=False)
        r_on = paper_ai.generate(big_en_prompt, subject_id="english", authoring_v2=True, reasoning_override=True)
    assert r_off["used_reasoning"] is False
    assert r_off["reasoning_chars"] == 0
    assert r_on["used_reasoning"] is True
    assert r_on["reasoning_chars"] == 1234

    # Verify DeepSeekClient sends thinking={"type":"enabled"} and cap=32768 for deepseek-chat when reasoning=True
    ds = DeepSeekClient(LLMSettings(api_key="sk-test", model="deepseek-chat", provider="DeepSeek"))
    sent_payloads: list[dict] = []

    class _FakeResp:
        headers = {"Content-Type": "application/json"}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(
                {
                    "model": "deepseek-chat",
                    "choices": [
                        {
                            "message": {"content": '{"ok":true}', "reasoning_content": "先分析题意"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 20},
                }
            ).encode("utf-8")

    ds.open_request = lambda req, timeout: (sent_payloads.append(json.loads(req.data.decode("utf-8"))), _FakeResp())[1]
    reply = ds.chat([{"role": "user", "content": "hi"}], reasoning=True, max_tokens=32768)
    assert sent_payloads[0]["thinking"] == {"type": "enabled"}
    assert sent_payloads[0]["max_tokens"] == 32768
    assert reply.reasoning_chars == len("先分析题意")


def test_attempt12_live_run_micro_regressions():
    # 1. '下表面' must NOT falsely match '下表' ghost-table gate
    assert stem_verifier._stem_requires_table("物体上表面受到5N压力，下表面受到12N压力，求浮力。") is False
    assert stem_verifier._stem_requires_table("下表为实验记录数据，请计算。") is True

    # 2. LaTeX row-break '\\' before variable '\\x' inside cases must NOT trigger broken_math
    assert draft_check.check_math_syntax(r"不等式组$\begin{cases}x-1>0,\\x\le 3\end{cases}$的解集。") == []

    # 3. Single-line sequential (1)...(2)...(3)... in short_answer splits into subparts cleanly
    raw = (
        "标题：科学单行分问测试\n"
        "大题：实验探究题 | 简答题 | 10\n"
        "1. 探究音调与频率的关系。请回答：（1）钢尺伸出越长，音调越____。（2）这种研究方法是____法。（3）请分析原因并说明理由。\n"
        "答案：低 | 转换 | 频率越低音调越低\n"
        "解析：音调由频率决定。\n"
    )
    parsed = parse_paste_text(raw, subject_id="zj_science")
    q1 = parsed["draft"]["sections"][0]["groups"][0]["questions"][0]
    assert len(q1["subparts"]) == 3
    assert print_rules.is_inline_blank_only_text(q1["subparts"][0]["stem"]) is True
    assert print_rules.is_inline_blank_only_text(q1["subparts"][1]["stem"]) is True
    assert print_rules.is_inline_blank_only_text(q1["subparts"][2]["stem"]) is False

    # 4. Forbidden topic '现在完成时（have/has + done）' must NOT expand to bare stopword 'have'
    pairs = stem_verifier._expand_forbidden_terms(["现在完成时（have/has + done）"])
    assert not any(term.lower() == "have" for _, term in pairs)

