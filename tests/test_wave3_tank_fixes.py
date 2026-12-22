"""Regression tests for Wave 3 Tank fixes:
- Cloze passage missing inline blanks (prompt + deterministic unpack auto-blank + draft_check warning)
- Chinese objective questions (polyphonic pinyin prompt + draft_check warning + collocation prompt)
"""
from __future__ import annotations

import json

from backend.draft_check import check_paper
from backend.structured import SYSTEM, unpack
from backend.text_parser import parse_paste_text


_WAVE2_CLOZE_PASSAGE = (
    "It was Monday morning. Lily got to school early. She wanted to clean the classroom before "
    "the first class. When she opened the door, she saw a small bag on the floor. She picked it "
    "up and looked inside. There was a library card and some money in it. Lily knew the card was "
    "Tom's, because his name was on it. Tom was in Class Three. Lily ran to his classroom and gave "
    "the bag back to him. Tom was very happy. 'Thank you so much!' he said. 'I looked for it "
    "everywhere this morning.' Lily smiled and said, 'You're welcome. We should always help each "
    "other.' Then she went back to her classroom and started to clean. That day, Lily felt very "
    "happy, because she did a good thing for her classmate."
)


def _wave2_cloze_payload(passage: str, *, q4_answer: str = "C", q4_options: list[str] | None = None) -> str:
    return json.dumps(
        {
            "title": "校园与周末",
            "target": {"count": 5, "points": 10, "minutes": 15},
            "sections": [
                {
                    "name": "完形填空",
                    "type": "cloze",
                    "points": 2,
                    "instruction": "阅读短文，从每题所给的四个选项中选出最佳选项。",
                    "passage": passage,
                    "questions": [
                        {
                            "stem": "(1)",
                            "options": ["Monday", "Tuesday", "Saturday", "Sunday"],
                            "answer": "A",
                            "explanation": "周一。",
                        },
                        {
                            "stem": "(2)",
                            "options": ["desk", "bag", "book", "pen"],
                            "answer": "B",
                            "explanation": "书包。",
                        },
                        {
                            "stem": "(3)",
                            "options": ["ID", "bus", "school", "library"],
                            "answer": "D",
                            "explanation": "library card。",
                        },
                        {
                            "stem": "(4)",
                            "options": q4_options or ["Class One", "Class Two", "Class Three", "Class Four"],
                            "answer": q4_answer,
                            "explanation": "三班。",
                        },
                        {
                            "stem": "(5)",
                            "options": ["tired", "angry", "sad", "happy"],
                            "answer": "D",
                            "explanation": "高兴。",
                        },
                    ],
                }
            ],
        },
        ensure_ascii=False,
    )


def test_prompts_contain_cloze_and_chinese_redlines():
    assert "完形填空（cloze）短文 passage 中必须把每题对应答案词挖空为 (1)____…(N)____" in SYSTEM
    assert "【假】期" in SYSTEM
    assert "严禁在选项中给考查字加注括号拼音" in SYSTEM
    assert "明亮的眼睛" in SYSTEM
    assert "美丽的教室" in SYSTEM


def test_unpack_auto_blanks_wave2_unblanked_cloze():
    res = unpack(_wave2_cloze_payload(_WAVE2_CLOZE_PASSAGE))
    assert not res.get("needs_review")
    text = res["text"]
    passage_block = text.split("材料：\n", 1)[1].split("\n材料结束", 1)[0]

    for idx in range(1, 6):
        assert f"({idx})____" in passage_block

    assert "It was (1)____ morning." in passage_block
    assert "a small (2)____ on the floor." in passage_block
    assert "There was a (3)____ card and some money in it." in passage_block
    assert "Tom was in (4)____." in passage_block
    assert "Tom was very (5)____." in passage_block
    assert "Monday" not in passage_block
    assert "library" not in passage_block
    assert "Class Three" not in passage_block
    # The first "bag" is blanked at (2)____; the second occurrence in "gave the bag back" is narrative context.
    assert "saw a small bag on the floor" not in passage_block
    # Ensure warning recorded.
    warnings = res.get("warnings") or []
    assert any("已按答案词自动挖空" in w for w in warnings)

    # Parsed document should now pass draft_check with no missing_inline_blanks warning.
    doc = parse_paste_text(text, subject_id="english")["draft"]
    report = check_paper(doc)
    assert not any(w["code"] == "missing_inline_blanks" for w in report["warnings"])


def test_unpack_keeps_already_blanked_cloze_untouched():
    blanked = (
        "It was (1)____ morning. Lily saw a small (2)____ on the floor. "
        "There was a (3)____ card inside. Tom was in (4)____. Tom was very (5)____."
    )
    res = unpack(_wave2_cloze_payload(blanked))
    passage_block = res["text"].split("材料：\n", 1)[1].split("\n材料结束", 1)[0]
    assert passage_block == blanked
    warnings = res.get("warnings") or []
    assert not any("完形填空短文" in w for w in warnings)


def test_unpack_warns_when_cloze_answer_cannot_be_located():
    res = unpack(
        _wave2_cloze_payload(
            _WAVE2_CLOZE_PASSAGE,
            q4_options=["Class Five", "Class Six", "Class Seven", "Class Eight"],
            q4_answer="C",
        )
    )
    warnings = res.get("warnings") or []
    assert any("仍缺少第 4 题的内联空位" in w for w in warnings)


def test_draft_check_flags_missing_inline_blanks_for_cloze_and_grammar():
    cloze_raw = (
        "标题：完形缺空测试\n"
        "大题：完形填空 | 完形填空 | 2\n"
        "说明：选出最佳选项。\n"
        "材料：\n"
        f"{_WAVE2_CLOZE_PASSAGE}\n"
        "材料结束\n"
        "1. (1)\nA. Monday\nB. Tuesday\nC. Saturday\nD. Sunday\n答案：A\n解析：周一。\n"
        "2. (2)\nA. desk\nB. bag\nC. book\nD. pen\n答案：B\n解析：包。\n"
        "组结束\n"
    )
    cloze_doc = parse_paste_text(cloze_raw, subject_id="english")["draft"]
    cloze_report = check_paper(cloze_doc)
    assert any(w["code"] == "missing_inline_blanks" for w in cloze_report["warnings"])

    grammar_raw = (
        "标题：语法缺空测试\n"
        "大题：语法填空 | 语法填空 | 2\n"
        "说明：填空。\n"
        "材料：\n"
        "Last weekend we (1)____ (go) to the park and saw many birds.\n"
        "材料结束\n"
        "1. (1)\n答案：went\n解析：过去式。\n"
        "2. (2)\n答案：saw\n解析：过去式。\n"
        "组结束\n"
    )
    grammar_doc = parse_paste_text(grammar_raw, subject_id="english")["draft"]
    grammar_report = check_paper(grammar_doc)
    assert any(w["code"] == "missing_inline_blanks" for w in grammar_report["warnings"])


def test_draft_check_flags_pinyin_all_same_options_only_when_suspicious():
    bad_raw = (
        "标题：三年级语文测试\n"
        "大题：识字词句基础 | 选择题 | 3\n"
        "1. 下列词语中，加点字的读音完全相同的一组是（　　）\n"
        "A. 假（jiǎ）期　假（jiǎ）装\n"
        "B. 背（bēi）包　背（bēi）诵\n"
        "C. 圈（quān）画　圆圈（quān）\n"
        "D. 挑（tiāo）选　挑（tiāo）战\n"
        "答案：C\n"
        "解析：C项相同。\n"
    )
    bad_doc = parse_paste_text(bad_raw, subject_id="chinese")["draft"]
    bad_report = check_paper(bad_doc)
    assert any(w["code"] == "pinyin_all_same_options" for w in bad_report["warnings"])

    good_bracket_raw = (
        "标题：三年级语文测试\n"
        "大题：识字词句基础 | 选择题 | 3\n"
        "1. 下列词语中，加点字的读音完全相同的一组是（　　）\n"
        "A. 【假】期　【假】装\n"
        "B. 【背】包　【背】诵\n"
        "C. 【圈】画　圆【圈】\n"
        "D. 【挑】选　【挑】战\n"
        "答案：C\n"
        "解析：C项两个“圈”都读 quān。\n"
    )
    good_doc = parse_paste_text(good_bracket_raw, subject_id="chinese")["draft"]
    good_report = check_paper(good_doc)
    assert not any(w["code"] == "pinyin_all_same_options" for w in good_report["warnings"])
