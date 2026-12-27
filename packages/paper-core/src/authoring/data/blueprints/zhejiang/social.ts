import type { RegionSpecV2 } from "../../../types.ts";

export const ZHEJIANG_SOCIAL_BLUEPRINTS: RegionSpecV2[] = [
  {
    id: "zhejiang.social.zhongkao_standard",
    name: "浙江初中社会·道德与法治综合模拟卷（100分标准结构）",
    region: "浙江",
    stage: "junior",
    subjectId: "social",
    examType: "期末/中考模拟",
    applicableYear: "2025-2026",
    source: "浙江省初中社会/道法常规笔试参考结构（判断6+选择40+综合材料54=100分；史/地/道法分值比例与范围由教师按本校进度配置，不写死固定配比）",
    sourceStatus: "verified",
    templateNote: "默认参考模板（可按本校进度调整）",
    sections: [
      {
        id: "s_soc_tf",
        type: "true_false",
        title: "判断题",
        requirements: ["史/地/道法题量分布随教师配置比例或所选单元灵活分配"],
        groups: [{ id: "g_tf", count: 6, points: 1 }],
      },
      {
        id: "s_soc_choice",
        type: "choice",
        title: "选择题",
        requirements: ["史/地/道法题量分布随教师配置比例或所选单元灵活分配"],
        groups: [{ id: "g_choice", count: 20, points: 2 }],
      },
      {
        id: "s_soc_analysis",
        type: "short_answer",
        title: "综合材料分析题",
        requirements: ["历史、地理与道德与法治分值比例与考查模块按教师配置覆盖，严禁套用写死的固定配比"],
        groups: [{ id: "g_analysis", count: 4, itemPoints: [12, 14, 14, 14], hasPassage: true }],
      },
    ],
  },
];
