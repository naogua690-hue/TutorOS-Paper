export const KNOWN_SECTION_TYPES = new Set([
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
]);

export const SECTION_TYPE_ALIASES: Record<string, string> = {
  选择: "choice",
  选择题: "choice",
  单项选择: "choice",
  判断: "true_false",
  判断题: "true_false",
  是非: "true_false",
  是非题: "true_false",
  正误: "true_false",
  正误判断: "true_false",
  对错: "true_false",
  对错题: "true_false",
  "true/false": "true_false",
  "true-false": "true_false",
  true_false: "true_false",
  "t/f": "true_false",
  tf: "true_false",
  阅读: "reading",
  阅读理解: "reading",
  完形: "cloze",
  完形填空: "cloze",
  语法填空: "grammar",
  语填: "grammar",
  选词填空: "word_bank",
  翻译: "translation",
  填空: "fill",
  填空题: "fill",
  计算: "calculation",
  计算题: "calculation",
  简答: "short_answer",
  简答题: "short_answer",
  解答: "solution",
  解答题: "solution",
  写作: "writing",
  书面表达: "writing",
  作文: "writing",
  短写作: "writing",
  看词写句: "writing",
  造句: "writing",
  写句子: "writing",
  句型转换: "short_answer",
  改错: "short_answer",
  短文改错: "short_answer",
  任务型阅读: "task_reading",
  综合: "general",
};

export const TITLE_RE = /^标题\s*[:：]\s*(.*)$/;
export const MINUTES_RE = /^(?:限时|考试时长|时长|建议用时|用时)\s*[:：]\s*(\d{1,3})\s*(?:分钟|min(?:utes?)?)\s*$/i;
export const SECTION_RE = /^大题\s*[:：]\s*(.*)$/;
export const DIRECTION_RE = /^说明\s*[:：]\s*(.*)$/;
export const PASSAGE_START_RE = /^材料\s*[:：]\s*(.*)$/;
export const PASSAGE_END_RE = /^材料结束\s*$/;
export const GROUP_END_RE = /^组结束\s*$/;
export const PAPER_END_RE = /^试卷结束\s*$/;
export const QUESTION_RE = /^(\d+)\s*[.．、]\s*(.*)$/;
export const OPTION_RE = /^([A-H])\s*[.．、]\s*(.*)$/;
export const SUBPART_RE = /^(?:[（(]\s*(\d{1,2})\s*[）)]|([①②③④⑤⑥⑦⑧⑨⑩]))\s*[.．、:：]?\s*(.+)$/;
export const INLINE_SCORE_PREFIX_RE = /^[（(\[【]\s*(?:本题(?:共|满)?|本小题(?:共|满)?|分值\s*[:：]?)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]\s*/;
export const INLINE_SCORE_SUFFIX_RE = /\s*[（(\[【]\s*(?:本题(?:共|满)?|本小题(?:共|满)?|共|分值\s*[:：]?)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]\s*$/;
export const NON_CONTINUATION_LINE_RE = /^(?:图\s*[:：]|[一二三四五六七八九十]+[、.．]|[（(]?\s*每(?:小)?题\s*\d+(?:\.\d+)?\s*分\s*[）)]?[。；;]?$)/;
export const POINTS_RE = /^分值\s*[:：]\s*(.*)$/;
export const ANSWER_RE = /^(?:参考答案|参考范文|范文|答案)\s*[:：]\s*(.*)$/;
export const WORD_BANK_LINE_RE =
  /^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$/i;

export const SECTION_SCORE_RE = /^(?:每(?:小)?题\s*)?(\d+(?:\.\d+)?)\s*(?:分)?$/;
export const COLLAPSED_ANS_ITEM_RE = /^(\d+)\s*[.．、:：]\s*(.+)$/;
export const EXPLANATION_RE = /^解析\s*[:：]\s*(.*)$/;
export const RUBRIC_RE = /^(?:评分(?:标准|要点|细则)?)\s*[:：]\s*(.*)$/;
export const RUBRIC_LEADING_PREFIX_RE = /^(?:(?:评分(?:标准|要点|细则)?|采分点)\s*[:：]\s*)+/;

export const IMAGE_RE = /^图\s*[:：]\s*([a-f0-9]{64})(?:\s*\|\s*(.*))?$/;
export const FENCE_RE = /^```[a-zA-Z0-9_-]*\s*$/;
