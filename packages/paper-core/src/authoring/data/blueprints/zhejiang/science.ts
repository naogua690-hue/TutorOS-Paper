import type { RegionSpecV2 } from "../../../types.ts";

export const ZHEJIANG_SCIENCE_BLUEPRINTS: RegionSpecV2[] = [
  {
    id: "zhejiang.science.zhongkao_standard",
    name: "浙江初中科学综合模拟卷（160分标准结构）",
    region: "浙江",
    stage: "junior",
    subjectId: "science",
    examType: "期末/中考模拟",
    applicableYear: "2025-2026",
    source: "浙江省初中科学统考常规笔试结构（选择45+填空35+实验探究40+综合应用40=160分）",
    sourceStatus: "verified",
    templateNote: "默认参考模板（可按本校进度调整）",
    sections: [
      {
        id: "s_sci_choice",
        type: "choice",
        title: "选择题",
        groups: [{ id: "g_choice", count: 15, points: 3 }],
      },
      {
        id: "s_sci_fill",
        type: "fill",
        title: "填空题",
        groups: [{ id: "g_fill", count: 7, points: 5 }],
      },
      {
        id: "s_sci_exp",
        type: "short_answer",
        title: "实验探究题",
        groups: [{ id: "g_exp", count: 4, points: 10 }],
      },
      {
        id: "s_sci_comp",
        type: "solution",
        title: "综合应用题",
        groups: [{ id: "g_comp", count: 6, itemPoints: [6, 6, 6, 6, 8, 8] }],
      },
    ],
  },
];
