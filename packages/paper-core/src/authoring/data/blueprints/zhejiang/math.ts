import type { RegionSpecV2 } from "../../../types.ts";

export const ZHEJIANG_MATH_BLUEPRINTS: RegionSpecV2[] = [
  {
    id: "zhejiang.math.zhongkao_standard",
    name: "浙江初中数学综合模拟卷（120分标准结构）",
    region: "浙江",
    stage: "junior",
    subjectId: "math",
    examType: "期末/中考模拟",
    applicableYear: "2025-2026",
    source: "浙江省初中数学统考常规笔试结构（选择题30+填空题18+解答题72=120分）",
    sourceStatus: "verified",
    templateNote: "默认参考模板（可按本校进度调整）",
    sections: [
      {
        id: "s_math_choice",
        type: "choice",
        title: "选择题",
        groups: [{ id: "g_choice", count: 10, points: 3 }],
      },
      {
        id: "s_math_fill",
        type: "fill",
        title: "填空题",
        groups: [{ id: "g_fill", count: 6, points: 3 }],
      },
      {
        id: "s_math_solution",
        type: "solution",
        title: "解答题",
        groups: [
          { id: "g_sol_basic", label: "基础解答", count: 4, itemPoints: [6, 6, 8, 8] },
          { id: "g_sol_mid", label: "中档综合", count: 2, itemPoints: [10, 10] },
          { id: "g_sol_hard", label: "压轴探究", count: 2, itemPoints: [12, 12] },
        ],
      },
    ],
  },
];
