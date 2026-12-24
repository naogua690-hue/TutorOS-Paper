import type { MethodCard } from "../../types.ts";

export const CHINESE_METHOD_CARDS: MethodCard[] = [
  {
    id: "chinese.core.v1",
    version: 1,
    subject: "chinese",
    sectionType: "*",
    goals: ["comprehensive_exam", "quick_quiz", "pre_exam_review", "foundation_remediation", "knowledge_discrimination", "error_adaptation"],
    priority: 20,
    hardRules: [
      "字音字形题严禁拿冷僻多音字制造争议；成语/病句题须保证唯一明确错误或唯一正确项。",
      "古诗文默写与文言文实词释义必须严格以现行统编教材注释为准，不编造伪古文或伪出处。",
    ],
    instructions: [
      "现代文阅读须明确区分文学类（赏析语言、人物形象、主旨情感）与实用/非连续性文本（信息筛查、图文推断、观点评价）。",
      "主观简答题答案须分点作答并标明采分要点（如“手法1分+内容分析2分+情感主旨1分”）。",
    ],
  },
  {
    id: "chinese.writing.v1",
    version: 1,
    subject: "chinese",
    sectionType: "writing",
    goals: ["comprehensive_exam", "pre_exam_review"],
    priority: 30,
    instructions: [
      "作文题须给出清晰情境导语、文体要求、字数要求（如不少于600字）及避雷要求（不得抄袭、不得出现真实校名姓名），并附分档评分标准与写作立意思路。",
    ],
  },
];
