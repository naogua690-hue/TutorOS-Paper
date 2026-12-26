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
      "答案与解析结论完全一致，选择题确保唯一解且题间互不泄答。",
      "严格按给定题量与分值出题，不得擅自缩水或增删大题。",
    ],
    instructions: [
      "选择题正确选项字母分布均衡，避免连续 3 题相同。",
      "主观题全部评分硬要求必须直接写进学生题干，杜绝隐藏扣分项。",
    ],
  },
];
