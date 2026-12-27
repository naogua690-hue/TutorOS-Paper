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
      "保留教师提供的文本与出处，其余原创。多篇阅读默认切换主题和体裁，应用文保留必要的可查信息。",
      "每道设问前提必须在原文中准确定位，严禁凭空编造原文未提及的细节。",
    ],
    instructions: [
      "篇幅与设问深度匹配学段：避免全篇只有照抄原句的浅层细节题，合理搭配细节理解、推理判断、词义猜测或主旨大意。",
      "默认可组合证据定位与因果推断、跨段整合与立场辨析，教师指定优先。每个干扰项对应真实错因，遮文盲猜能凭常识选对就重写。",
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
      "每空一词只约束指定填词空。独立问答单列，原文末尾不再挖空。",
      "选项池（如 A–E 五选四）必须完整写在材料块或题干中，多余项数等于候选数减实际选句空数，所选句核对时态、指代和前后衔接。",
    ],
    instructions: [
      "开放性尾题按需求标明字数限制，在答案中给出示范答句及采分要点。",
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
      "短文按本次结构给每个空编对应题号，答案词不留在原位。",
      "短文空位编号、数量与下方小题编号 100% 一一对应。",
    ],
    instructions: [
      "编写情节完整、逻辑连贯的原创英语短文，以实词辨析（名词、动词、形容词、副词）、上下文逻辑线索与固定搭配为主，不要做成纯动词时态单选题。",
      "把各选项代回全文，用语境线索支持唯一答案。次优项语法可通，说明弱在哪里；若两项同样成立，补线索或改选项，不编造证据。",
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
      "备选词库单列一次，词数按题组指定。按要求给词根原形（lemma）或原词，避免重复和无意多解。",
      "消耗核对模板：逐空核对词库消耗，默认每词限用一次，多余数等于词数减空数。教师允许复用时写明规则，避免换位后仍同样成立。",
      "词库已给词允许在材料出现，避免直接给出待考变形。",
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
      "单词拼写每空一词，给足提示与单复数线索。语篇类在文中按题号标清提示，开放空注明等价答案。",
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
      "按要求区分单句与语篇填空。提示词紧跟对应空位，核对代入后的完整句子。",
      "无提示空通常一词，括号给词按语法需要可多词，如 more beautiful、to do、don’t forget。教师限定一词时改写题干使答案满足，不擅自加限制。",
      "通读上下文核对时态与时间状语、主谓一致；合理多解（如 to clean / cleaning、will go / are going to go）须收紧语境或在解析中注明等价答案。",
      "无提示空优先选冠词、介词、连词、代词，试换搭配（talk to / with）或情态动词（can / may），仍成立就补足语境或换考点。保留多解时答案填代表词，解析列出其他可接受解，不得用 | 拆成多空。",
    ],
    instructions: [
      "综合练习按题量分散考点，专项聚焦教师指定内容，不强凑有提示和无提示的空数。",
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
      "写作题必须包含完整题干、评分要点、参考范文与解析。",
      "全部评分硬要求（要点条目、词数范围、是否不得出现真实姓名校名）100% 写进学生题干，杜绝隐藏扣分项。",
    ],
    instructions: [
      "情境贴合本学段学生生活，明确必要内容和篇幅，范文严格符合题干要求。",
    ],
  },
];
