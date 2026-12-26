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
      "每篇阅读必须是一篇完整连贯的原创英语短文。以下篇幅与体裁均为默认建议，教师指定优先：每篇 3–4 段，七年级每篇 160–220 词，八九年级每篇 220–320 词；多篇阅读按应用文/记叙文/说明文/议论文梯度编排，每篇严格围绕独立主题。",
      "每道设问前提必须在原文中准确定位，严禁凭空编造原文未提及的细节。",
    ],
    instructions: [
      "篇幅与设问深度匹配学段：避免全篇只有照抄原句的浅层细节题，合理搭配细节理解、推理判断、词义猜测或主旨大意。",
      "默认可组合证据定位与因果推断、跨段整合与立场辨析，教师指定优先。每个干扰项对应真实错因，遮文盲猜能凭常识选对就重写。坏例：常识凑项；好例：把可能好处误作原文明示动机。",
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
      "短文中必须把每个空位挖空为全卷连续题号格式（如 (21)____ … (35)____），严禁将答案词原样留在短文中。",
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
      "【词库词根与唯一性清单】备选词库须列在短文开头，严格按词根原形（lemma）给出且数量与蓝图 wordBankSize 一致（如 10 词填 9 空，恰留 1 个多余干扰词）；严禁出现重复词或同词根派生词并列（如不可同时列出 friend 与 friendly、care 与 careful）。",
      "【消耗核对模板】命题时须逐空完成词库消耗核对：每个已用词根仅消耗 1 次（不重用、不遗漏），未用干扰词恰剩 wordBankSize - 空位数 个，且每空在且仅在目标位置成立（严禁两空互换也完全通顺导致多解）。",
      "短文空位按全卷连续题号标出（如 (36)____ … (44)____），且备选词库与目标答案词严禁在前文阅读理解或完形填空材料中提前原词泄露；JSON 输出时每道小题的 stem 仅写空位题号（如 (36)____），严禁在小题中重复抄写完整短文句子。",
    ],
    instructions: [
      "结合固定搭配、句法位置与上下文语义设置选词依据，适量安排需要词形变化的空位（名词单复数、已学动词时态、形容词/副词比较级或词性转换），严格遵守本学段语法范围。",
      "多余干扰词选用同词性或近义词以提高辨析度；每题解析须按「原词 → 变形后形式 → 语法/语境依据」写明，并在末题解析中点明未选多余词。",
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
      "语篇类单词拼写配 1 篇连贯短文，空位按全卷连续题号标清中文提示（如 (45)____ (决定)）；开放空允许等价答案，指定词形时给词根。",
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
      "语篇语法填空必须配 1 篇连贯短文，空位按全卷连续题号标为 (51)____ 或 (51)____ (give)，严禁拆成互不相关的单句；JSON 输出时每道小题的 stem 仅写空位题号与提示词（如 (51)____ (give)），严禁在小题中重复抄写完整句子。",
      "通读上下文核对时态与时间状语、主谓一致；合理多解（如 to clean / cleaning、will go / are going to go）须收紧语境或在解析中注明等价答案。",
      "无提示词空优先考查冠词、介词、连词、代词等唯一解虚词；若考查情态动词或时间连词存在合理多解，答案填代表词，解析列出其他可接受解（如 can / may），不得用 | 拆成多空。",
    ],
    instructions: [
      "10 空语法填空覆盖 4–5 类本学段已学核心语法点（已学动词时态、非谓语、名词单复数、形容词/副词比较级、介词、连词、冠词、代词），严禁超出学段语法范围，避免大半全考同一时态。",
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
      "写作题必须包含完整题干、评分要点、参考范文与解析（纯文本模式带全卷连续题号如 61. ，JSON 模式 stem 不含题号以避免重复编号）。",
      "全部评分硬要求（要点条目、词数范围、是否不得出现真实姓名校名）100% 写进学生题干，杜绝隐藏扣分项。",
    ],
    instructions: [
      "情境贴合本学段学生生活，给出 3–4 个清晰内容要点和明确词数要求，参考范文自然地道且严格符合题干字数与要点。",
    ],
  },
];
