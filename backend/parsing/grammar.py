"""Grammar for text parser."""
from __future__ import annotations

import re


KNOWN_SECTION_TYPES = {
    "choice",
    "true_false",
    "reading",
    "cloze",
    "grammar",
    "word_bank",
    "translation",
    "fill",
    "calculation",
    "short_answer",
    "solution",
    "writing",
    "task_reading",
    "general",
}
_SECTION_TYPE_ALIASES = {
    "选择": "choice",
    "选择题": "choice",
    "单项选择": "choice",
    "判断": "true_false",
    "判断题": "true_false",
    "是非": "true_false",
    "是非题": "true_false",
    "正误": "true_false",
    "正误判断": "true_false",
    "对错": "true_false",
    "对错题": "true_false",
    "true/false": "true_false",
    "true-false": "true_false",
    "true_false": "true_false",
    "t/f": "true_false",
    "tf": "true_false",
    "阅读": "reading",
    "阅读理解": "reading",
    "完形": "cloze",
    "完形填空": "cloze",
    "语法填空": "grammar",
    "语填": "grammar",
    "选词填空": "word_bank",
    "翻译": "translation",
    "填空": "fill",
    "填空题": "fill",
    "计算": "calculation",
    "计算题": "calculation",
    "简答": "short_answer",
    "简答题": "short_answer",
    "解答": "solution",
    "解答题": "solution",
    "写作": "writing",
    "书面表达": "writing",
    "作文": "writing",
    "短写作": "writing",
    "看词写句": "writing",
    "造句": "writing",
    "写句子": "writing",
    "句型转换": "short_answer",
    "改错": "short_answer",
    "短文改错": "short_answer",
    "任务型阅读": "task_reading",
    "综合": "general",
}
_TITLE_RE = re.compile(r"^标题\s*[:：]\s*(.*)$")
_MINUTES_RE = re.compile(r"^(?:限时|考试时长|时长|建议用时|用时)\s*[:：]\s*(\d{1,3})\s*(?:分钟|min(?:utes?)?)\s*$", re.I)
_SECTION_RE = re.compile(r"^大题\s*[:：]\s*(.*)$")
_DIRECTION_RE = re.compile(r"^说明\s*[:：]\s*(.*)$")
_PASSAGE_START_RE = re.compile(r"^材料\s*[:：]\s*(.*)$")
_PASSAGE_END_RE = re.compile(r"^材料结束\s*$")
_PASSAGE_INLINE_END_RE = re.compile(r"^(.*?)(?<!“)\s*材料结束\s*$")
_GROUP_END_RE = re.compile(r"^组结束\s*$")
_PAPER_END_RE = re.compile(r"^试卷结束\s*$")
_QUESTION_RE = re.compile(r"^(\d+)\s*[.．、]\s*(.*)$")
_OPTION_RE = re.compile(r"^([A-H])\s*[.．、]\s*(.*)$")
_SUBPART_RE = re.compile(
    r"^(?:[（(]\s*(\d{1,2})\s*[）)]|([①②③④⑤⑥⑦⑧⑨⑩]))\s*[.．、:：]?\s*(.+)$"
)
_INLINE_SCORE_PREFIX_RE = re.compile(
    r"^[（(\[【]\s*(?:本题(?:共|满)?|本小题(?:共|满)?|分值\s*[:：]?)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]\s*"
)
_INLINE_SCORE_SUFFIX_RE = re.compile(
    r"\s*[（(\[【]\s*(?:本题(?:共|满)?|本小题(?:共|满)?|共|分值\s*[:：]?)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]\s*$"
)
_NON_CONTINUATION_LINE_RE = re.compile(
    r"^(?:图\s*[:：]|[一二三四五六七八九十]+[、.．]|[（(]?\s*每(?:小)?题\s*\d+(?:\.\d+)?\s*分\s*[）)]?[。；;]?$)"
)
_POINTS_RE = re.compile(r"^分值\s*[:：]\s*(.*)$")
_ANSWER_RE = re.compile(r"^(?:参考答案|参考范文|范文|答案)\s*[:：]\s*(.*)$")
_WORD_BANK_LINE_RE = re.compile(
    r"^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$",
    re.I,
)
_SECTION_SCORE_RE = re.compile(r"^(?:每(?:小)?题\s*)?(\d+(?:\.\d+)?)\s*(?:分)?$")
_COLLAPSED_ANS_ITEM_RE = re.compile(r"^(\d+)\s*[.．、:：]\s*(.+)$")
_EXPLANATION_RE = re.compile(r"^解析\s*[:：]\s*(.*)$")
_RUBRIC_RE = re.compile(r"^(?:评分(?:标准|要点|细则)?)\s*[:：]\s*(.*)$")
_RUBRIC_LEADING_PREFIX_RE = re.compile(r"^(?:(?:评分(?:标准|要点|细则)?|采分点)\s*[:：]\s*)+")
_IMAGE_RE = re.compile(r"^图\s*[:：]\s*([a-f0-9]{64})(?:\s*\|\s*(.*))?$")
_FENCE_RE = re.compile(r"^```[a-zA-Z0-9_-]*\s*$")
