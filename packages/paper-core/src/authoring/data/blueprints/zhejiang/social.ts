import type { RegionSpecV2 } from "../../../types.ts";

export const ZHEJIANG_SOCIAL_BLUEPRINTS: RegionSpecV2[] = [
  {
    id: "zhejiang.social.zhongkao_standard",
    name: "浙江初中社会·道德与法治综合模拟卷（100分标准结构）",
    region: "浙江",
    subjectId: "social",
    examType: "期末/中考模拟",
    applicableYear: "2025-2026",
    source: "浙江省初中社会/道法常规笔试结构（判断6+选择40+综合材料54=100分）",
    sourceStatus: "verified",
    sections: [
      {
        id: "s_soc_tf",
        type: "true_false",
        title: "判断题",
        groups: [{ id: "g_tf", count: 6, points: 1 }],
      },
      {
        id: "s_soc_choice",
        type: "choice",
        title: "选择题",
        groups: [{ id: "g_choice", count: 20, points: 2 }],
      },
      {
        id: "s_soc_analysis",
        type: "short_answer",
        title: "综合材料分析题",
        groups: [{ id: "g_analysis", count: 4, itemPoints: [12, 14, 14, 14], hasPassage: true }],
      },
    ],
  },
];
