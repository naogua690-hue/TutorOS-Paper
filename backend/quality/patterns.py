"""Patterns for draft check."""
from __future__ import annotations

import re


# Allowed LaTeX commands across KaTeX / OMML / Typst round-trip subset
_KNOWN_TEX_COMMANDS = {
    "frac", "dfrac", "tfrac", "sqrt", "mathrm", "text", "textbf", "textit", "ce",
    "mathbb", "mathbf", "mathit", "mathcal",
    "left", "right", "cdot", "times", "div", "pm", "mp", "le", "leq", "ge", "geq",
    "ne", "neq", "approx", "equiv", "sim", "backsim", "cong", "propto", "infty",
    "alpha", "beta", "gamma", "delta", "theta", "lambda", "mu", "pi", "rho", "sigma",
    "phi", "omega", "Delta", "Omega", "Sigma", "Pi", "Phi",
    "sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "lg", "lim", "max", "min",
    "sum", "prod", "int", "angle", "triangle", "perp", "parallel", "circ", "degree",
    "odot", "bigcirc", "square", "Box", "mid",
    "overline", "underline", "vec", "hat", "bar", "tilde", "dot",
    "begin", "end", "cases", "matrix", "pmatrix", "bmatrix", "aligned",
    "rightarrow", "leftarrow", "leftrightarrow", "Rightarrow", "Leftarrow", "Leftrightarrow",
    "uparrow", "downarrow", "to", "implies", "iff", "Longrightarrow", "Longleftarrow", "Longleftrightarrow",
    "xrightarrow", "xleftarrow",
    "rightleftharpoons", "longrightarrow", "in", "notin", "subset", "subseteq", "cup", "cap",
    "emptyset", "forall", "exists", "because", "therefore", "dots", "cdots", "ldots",
    "quad", "qquad", ",", ";", ":", "!", " ", "{", "}", "%", "$", "&", "#", "_", "\\",
}
_FORBIDDEN_TEX_MACROS = {"def", "gdef", "edef", "xdef", "newcommand", "renewcommand", "input", "include", "write18", "catcode"}
_LEAK_IN_STEM_RE = re.compile(r"(?:参考答案|标准答案|正确答案)\s*[:：]\s*\S+")
_OBJECTIVE_QTYPES = {"choice", "true_false"}
_OBJECTIVE_SEC_TYPES = {"choice", "true_false", "cloze", "grammar", "word_bank"}
_LEADING_CN_SEC_RE = re.compile(r"^[一二三四五六七八九十百]+[、.．]\s*")
_NUMBERED_PART_SEC_RE = re.compile(r"[（(][一二三四五六七八九十\d]+[）)]\s*$|第[一二三四五六七八九十\d]+部分")
_SYNONYM_BASIC_SECTION_TITLES: dict[str, dict[str, str]] = {
    "choice": {
        "选择": "choice::single",
        "选择题": "choice::single",
        "单选": "choice::single",
        "单选题": "choice::single",
        "单项选择": "choice::single",
        "单项选择题": "choice::single",
    },
    "fill": {
        "填空": "fill::basic",
        "填空题": "fill::basic",
    },
}
_BARE_NUMBERED_LINE_RE = re.compile(
    r"^\s*\d+\s*[.．、]\s*(?:[（(\[]\s*\d+\s*[)）\]]\s*(?:_{2,}|＿{2,})?|_{2,}\s*\d*\s*_{0,}|＿{2,}\s*\d*\s*＿{0,}|\[\[\s*\d+\s*\]\])?\s*$"
)
_INLINE_BLANK_TOKEN_RE = re.compile(
    r"(?:[（(](\d+)[)）]\s*[＿_]{2,}|[＿_]{2,}(\d+)[＿_]{2,}|\[\[(\d+)\]\])"
)
_PINYIN_SAME_STEM_RE = re.compile(r"读音.{0,6}(?:完全)?(?:相同|一致|一样)")
_BRACKET_PINYIN_RE = re.compile(r"[（(]\s*([a-zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü]+)\s*[)）]", re.I)
_DICTATION_HINT_RE = re.compile(r"默写|补写|名句|诗句|上句|下句|古诗文|填句|填入.{0,4}句")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_EQ_HINT_RE = re.compile(r"[=＝→⟶⇌]|->|\\rightarrow|\\xrightarrow|\\rightleftharpoons")
_GENERIC_STOP_ANSWERS = {
    "正确", "错误", "对", "错", "是", "否", "true", "false", "t", "f",
    "以上都是", "以上均正确", "以上说法均正确", "都不正确", "无", "略",
}
_LEADING_QNO_RE = re.compile(r"^\s*(?:第\s*\d+\s*题[：:、.．\s]*|\d+\s*[.．、)）]\s*)")
_TRAILING_EMPTY_PARENS_RE = re.compile(r"(?:[\s\u3000]*[（(][\s\u3000]*[）)])+[\s\u3000]*$")
_STEM_DUP_STRIP_RE = re.compile(r"[\s\u3000$＄，,。．.；;：:、！？!?'\"“”‘’（）()［］\[\]【】《》〈〉「」『』{}…·_＿]+")
_PASSAGE_SLOT_SEC_TYPES = {"cloze", "grammar", "word_bank"}
_PASSAGE_SLOT_AUX_SEC_TYPES = {"fill", "task_reading", "translation"}
_PASSAGE_SLOT_STEM_RE = re.compile(
    r"^(?:"
    r"[（(]?\s*\d{1,3}\s*[)）]?\s*(?:[（(][^()\n（）]{1,30}[)）])?"
    r"|(?:choose\s+the\s+best\s+(?:word|answer|option)|which\s+sentence\s+can\s+be\s+put|fill\s+in\s+(?:the\s+)?blank)\b.*"
    r"|(?:用方框中所给词|根据(?:中文|括号|首字母|所给词|语境)提示|语法填空|选词填空|完形填空|短文填空|词汇运用|单词拼写|填入|空位|第\s*\d+\s*空).*"
    r")$",
    re.I,
)
_WORD_BANK_HEADER_RE = re.compile(
    r"^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$",
    re.I,
)
_ESSAY_GIVEN_SCAFFOLD_CLAIM_RE = re.compile(
    r"(?:(?:邮件|书信|短文|文章|日记|演讲稿|发言稿|通知|信件)?(?:开头(?:和结尾|与结尾|及结尾)?|首句|首尾|信头|开头部分))\s*(?:已|已经)?\s*(?:给出|给好|提供|如下|如下所示|写好)"
)
_ENGLISH_SCAFFOLD_LINE_RE = re.compile(
    r"(?:^|[\n\r：:。])\s*(?:"
    r"(?:Dear|Hi|Hello)\s+[A-Z][A-Za-z.\-']*(?:\s+[A-Z][A-Za-z.\-']*)?\s*[,，!！]?"
    r"|(?:Boys\s+and\s+girls|Ladies\s+and\s+gentlemen|Good\s+(?:morning|afternoon|evening)|My\s+dear\s+friends)\s*[,，!！]?"
    r"|(?:[A-Z][A-Za-z']*(?:\s+[A-Za-z',\-]+){2,}(?:\s*(?:_{2,}|\.{3,}|…{1,2}|[,，.!?]))?)"
    r")",
    re.M,
)
