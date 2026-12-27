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
      "独立试做学生可见题面，确认条件充分且相容。答案、解析和评分依据只放教师区。",
      "答案与解析结论完全一致，单选要有唯一最佳项，多选列全，题间互不泄答。解析逐项说明错误选项的排除依据。",
      "严格按给定题量与分值出题，不得擅自缩水或增删大题。",
    ],
    instructions: [
      "同一空只填一个代表答案，等价答案在解析注明；仅多空用 | 分隔。",
      "选择题先保证答案正确，再检查字母分布，不为打散答案改键。",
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
