import type { MethodCard } from "../../../types.ts";

export const ENGLISH_METHOD_CARDS: MethodCard[] = [
  {
    id: "english.reading.comprehension",
    version: 1,
    subject: "english",
    sectionType: "reading",
    goals: ["comprehensive_exam", "context_comprehension", "pre_exam_review"],
    priority: 20,
    hardRules: [
      "每篇阅读必须是一篇完整连贯的原创英语短文，用「材料：」「材料结束」包裹，题后写「组结束」。",
      "每道设问前提必须在原文中准确定位，严禁凭空编造原文未提及的细节。",
    ],
    instructions: [
      "篇幅与设问深度匹配学段：避免全篇只有照抄原句的浅层细节题，合理搭配细节理解、推理判断、词义猜测或主旨大意。",
      "干扰项采用张冠李戴、范围扩大或因果倒置设计，避免一眼看出错误的凑数选项。",
      "解析直接引用原文关键句说明依据，不止写选项字母。",
    ],
  },
  {
    id: "english.task_reading.standard",
    version: 1,
    subject: "english",
    sectionType: "task_reading",
    goals: ["comprehensive_exam", "context_comprehension", "pre_exam_review"],
    priority: 20,
    hardRules: [
      "若题目要求「每空一词」，答案必须严格为 1 个单词，严禁出现两个词组。",
      "选项池（如 A–E 五选四）必须完整写在材料块或题干中，且多余干扰项有明确排除依据。",
    ],
    instructions: [
      "开放性尾题（如观点/建议题）需标明字数限制，并在答案中给出清晰示范答句及采分要点。",
    ],
  },
  {
    id: "english.cloze.context",
    version: 1,
    subject: "english",
    sectionType: "cloze",
    goals: ["comprehensive_exam", "context_comprehension", "pre_exam_review"],
    priority: 20,
    skipWhenRequirementMatches: /只考(?:动词)?时态|专门.*时态.*完形|语法专项完形/,
    hardRules: [
      "短文中必须把每个空位挖空为 (1)____ … (N)____，严禁将答案词原样留在短文中。",
      "短文空位编号、数量与下方小题编号 100% 一一对应。",
    ],
    instructions: [
      "编写情节完整、逻辑连贯的原创英语短文，以实词辨析（名词、动词、形容词、副词）、上下文逻辑线索与固定搭配为主，不要做成纯动词时态单选题。",
      "四个选项尽量保持词性一致、语法形式一致，靠语境线索而非单句语法漏洞决定唯一答案。",
    ],
  },
  {
    id: "english.word_bank.knowledge",
    version: 1,
    subject: "english",
    sectionType: "word_bank",
    goals: ["comprehensive_exam", "knowledge_discrimination", "pre_exam_review", "quick_quiz"],
    priority: 20,
    hardRules: [
      "在「材料：」首行给出清晰备选词库（如：备选词：word1  word2  ...），短文空位用 (1)____ … (N)____ 标出。",
      "核对每个备选词是否在且仅在目标空位成立，严禁两空互换也完全通顺导致多解。",
    ],
    instructions: [
      "结合固定搭配、句法位置与上下文语义设置选词依据，适量安排需要词形变化的空位（单复数、时态、词性转换）。",
      "若词库含多余干扰词，选择同词性或近义词以提高辨析度；解析写明选词依据及变形原因。",
    ],
  },
  {
    id: "english.fill.spelling",
    version: 1,
    subject: "english",
    sectionType: "fill",
    goals: ["comprehensive_exam", "knowledge_discrimination", "pre_exam_review", "quick_quiz"],
    priority: 20,
    hardRules: [
      "语篇类单词拼写用「材料：」「材料结束」包裹短文，空位标清中文提示（如 (1)____ (决定)）并确认每空一词唯一解。",
    ],
    instructions: [
      "考查本学段核心高频实词，结合语境合理考查名词复数、动词时态/非谓语或形容词副词变形，避免生僻词。",
    ],
  },
  {
    id: "english.grammar.passage",
    version: 1,
    subject: "english",
    sectionType: "grammar",
    goals: ["comprehensive_exam", "knowledge_discrimination", "pre_exam_review", "quick_quiz"],
    priority: 20,
    hardRules: [
      "语篇语法填空必须用「材料：」「材料结束」包裹 1 篇连贯短文，空位标为 (1)____ 或 (1)____ (give)，严禁拆成互不相关的单句。",
      "通读上下文核对时态与时间状语、主谓一致；合理多解（如 to clean / cleaning、will go / are going to go）必须收紧语境锁定唯一解或在答案中并列注明。",
    ],
    instructions: [
      "10 空语法填空覆盖 4–5 类本学段核心语法点（动词时态与语态、非谓语、名词单复数、形容词/副词比较级、介词、连词、冠词、代词），避免大半全考同一时态。",
      "有提示词空与无提示词（虚词）空比例合理（通常约 6–7 空有提示词、3–4 空无提示词）。",
    ],
  },
  {
    id: "english.writing.standard",
    version: 1,
    subject: "english",
    sectionType: "writing",
    goals: ["comprehensive_exam", "pre_exam_review", "quick_quiz"],
    priority: 20,
    hardRules: [
      "写作题必须带连续题号（如 61. ），题干、评分要点、参考范文（答案：）、解析完整齐全。",
      "全部评分硬要求（要点条目、词数范围、是否不得出现真实姓名校名）100% 写进学生题干，杜绝隐藏扣分项。",
      "多选写作题严禁给出互斥固定开头锁死其中一题。",
    ],
    instructions: [
      "情境贴合本学段学生生活，给出 3–4 个清晰内容要点和明确词数要求，参考范文自然地道且严格符合题干字数与要点。",
    ],
  },
];
