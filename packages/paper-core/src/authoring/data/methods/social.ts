import type { MethodCard } from "../../types.ts";

export const SOCIAL_METHOD_CARDS: MethodCard[] = [
  {
    id: "social.core.v1",
    version: 1,
    subject: "social",
    sectionType: "*",
    goals: ["comprehensive_exam", "quick_quiz", "pre_exam_review", "foundation_remediation", "knowledge_discrimination", "error_adaptation"],
    priority: 20,
    hardRules: [
      "严格坚持正确政治方向与历史/地理事实准确，严禁编造虚假年份、虚假法律条文或错误地图方位。",
      "判断题答案统一写“正确”或“错误”，解析必须点明错因或对应教材核心观点。",
      "单选依据材料选出唯一最优项，逐项解释适用范围，多选按要求列全；选择题与综合材料题严禁“喂答案式”设问（不得在题干或材料中直接给出答案结论）。",
    ],
    instructions: [
      "选择题优先采用与指定地区匹配的案例、时政热点或史料情境，避免死记硬背式纯概念默写。",
      "综合材料分析题可按材料设计递进设问，参考答案分点列出“教材观点 + 结合材料分析”采分细则。",
    ],
  },
];
