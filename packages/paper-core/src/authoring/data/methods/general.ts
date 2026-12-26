import type { MethodCard } from "../../types.ts";

export const GENERAL_METHOD_CARDS: MethodCard[] = [
  {
    id: "general.common.baseline",
    version: 1,
    subject: "general",
    sectionType: "*",
    goals: [
      "comprehensive_exam",
      "context_comprehension",
      "knowledge_discrimination",
      "error_adaptation",
      "foundation_remediation",
      "pre_exam_review",
      "quick_quiz",
    ],
    priority: 10,
    hardRules: [
      "学生卷题面严禁泄露答案、解析或步骤提示。",
      "答案与解析结论完全一致，选择题确保唯一解且题间互不泄答，解析逐项说明错误选项的排除依据。",
      "严格按给定题量与分值出题，不得擅自缩水或增删大题。",
    ],
    instructions: [
      "同一空只填一个代表答案，等价答案在解析注明；仅多空用 | 分隔。",
      "选择题正确选项字母分布均衡，避免连续 3 题相同。",
      "主观题全部评分硬要求必须直接写进学生题干，杜绝隐藏扣分项。",
    ],
  },
  {
    id: "general.evidence.v1",
    version: 1,
    subject: "general",
    sectionType: "evidence",
    goals: ["comprehensive_exam"],
    priority: 20,
    instructions: [
      "实验、材料题逐项核对学生可见条件能否支持全部评分点。默认可组合数据比较与反例检验、来源辨析与证据互证，教师指定优先。坏例：无对照却要求归因；好例：给两组数据，要求引用数据说明差异。",
    ],
  },
];
