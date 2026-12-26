import type { MethodCard } from "../../types.ts";

export const MATH_METHOD_CARDS: MethodCard[] = [
  {
    id: "math.core.v1",
    version: 1,
    subject: "math",
    sectionType: "*",
    goals: ["comprehensive_exam", "quick_quiz", "pre_exam_review", "foundation_remediation", "knowledge_discrimination", "error_adaptation"],
    priority: 20,
    hardRules: [
      "所有公式、分数、根式、不等式与几何符号统一使用标准 LaTeX（$...$），严禁出现未闭合美元符或乱码命令。",
      "先验证条件可实现（如三角形两边夹成的面积不超过两边乘积的一半），再反算验算，确保数值简洁合理、答案完整，分类讨论须覆盖全部可行情形，且与解析过程完全一致。",
      "若题目依赖几何图形或函数图像，必须明确给出完整文字条件（点坐标、边长、角度或解析式），严禁出现“如图所示”却无图且无文字等价条件。",
    ],
    instructions: [
      "选择题与填空题由易到难梯度排布，干扰项应源于真实易错点（符号错、漏解、单位或定义域忽略）。",
      "综合题默认可组合建模与反验、分类与边界检验，教师指定优先。坏例：平行弦只画同侧；好例：分别讨论同侧和异侧。",
    ],
  },
  {
    id: "math.solution.v1",
    version: 1,
    subject: "math",
    sectionType: "solution",
    goals: ["comprehensive_exam", "pre_exam_review"],
    priority: 30,
    instructions: [
      "解答题要求列表或画树状图时给出具体列举。分步书写，明确标注各小问及关键步骤分值，且采分点之和严格等于本题分值。",
      "若涉及分类讨论或舍去增根，解析中必须写明分类依据或检验步骤。",
    ],
  },
];
