import type { MethodCard } from "../../types.ts";

export const SCIENCE_METHOD_CARDS: MethodCard[] = [
  {
    id: "science.core.v1",
    version: 1,
    subject: "science",
    sectionType: "*",
    goals: ["comprehensive_exam", "quick_quiz", "pre_exam_review", "foundation_remediation", "knowledge_discrimination", "error_adaptation"],
    priority: 20,
    hardRules: [
      "定量题核对单位和量纲，代回真实数据验证。定性题检查证据能否支持结论，不把相关当因果。",
      "装置、材料和仪表须给足学生需要的部件、连接及参数。不引用未显示的字母标识。",
    ],
    instructions: [
      "实验默认可组合变量控制与误差诊断，或数据比较与反例检验，教师指定优先。",
      "变量探究题明确自变量、因变量及控制变量法，测量题按任务分析误差，观察题说明证据。",
      "综合应用题紧扣生活、工程或本地科技/生态情境，分小问递进考查概念解释与定量计算。",
    ],
  },
];
