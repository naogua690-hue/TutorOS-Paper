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
      "严格区分物理、化学、生物、地学概念与国际单位制（如 N、Pa、J、W、g/cm³、mol/L 等），计算过程带单位并核对量纲。",
      "化学方程式必须配平并注明反应条件、气体/沉淀符号；物理计算须明确给出 $g$ 取值（如 $g=10\\,\\text{N/kg}$）。",
      "严禁出现“如图实验装置”却未用文字清晰交代装置连接顺序、试剂名称或仪器参数的悬空设问。",
      "不支持的光学、电路等实验装置图严禁在题干或小问中引用未定义字母标识（如“纸板 F”“法线 ON”）；须用文字完整说明部件名称或改为已支持的标准图示。",
      "期中/期末/综合整卷须均衡覆盖本学期各核心知识模块（严禁单一章节占比过高），所有定量计算与推导题必须代入真实数据反算验证，确保量纲与物理化学逻辑自洽、答案唯一。",
    ],
    instructions: [
      "实验默认可组合变量控制与误差诊断，或数据比较与反例检验，教师指定优先。",
      "实验探究题须体现控制变量法、对照实验设计与误差分析，明确自变量、因变量与转换法指标。",
      "综合应用题紧扣生活、工程或浙江本土科技/生态情境，分小问递进考查概念解释与定量计算。",
    ],
  },
];
