import type { RegionSpecV2 } from "../../../types.ts";

export const ZHEJIANG_CHINESE_BLUEPRINTS: RegionSpecV2[] = [
  {
    id: "zhejiang.chinese.zhongkao_standard",
    name: "浙江初中语文综合模拟卷（120分标准结构）",
    region: "浙江",
    stage: "junior",
    subjectId: "chinese",
    examType: "期末/中考模拟",
    applicableYear: "2025-2026",
    source: "浙江省初中语文常规笔试结构（积累20+现代文阅读30+古诗文阅读20+写作50=120分）",
    sourceStatus: "verified",
    templateNote: "默认参考模板（可按本校进度调整）",
    sections: [
      {
        id: "s_chn_accum",
        type: "fill",
        title: "积累与运用",
        groups: [{ id: "g_accum", count: 5, points: 4 }],
      },
      {
        id: "s_chn_modern",
        type: "reading",
        title: "现代文阅读",
        groups: [
          { id: "g_modern_1", label: "文学类文本阅读", count: 4, points: 4, hasPassage: true },
          { id: "g_modern_2", label: "非连续性/实用类文本阅读", count: 4, itemPoints: [3, 3, 4, 4], hasPassage: true },
        ],
      },
      {
        id: "s_chn_classical",
        type: "reading",
        title: "古诗文阅读",
        groups: [
          { id: "g_poem", label: "古诗词鉴赏", count: 2, points: 3, hasPassage: true },
          { id: "g_wenyan", label: "文言文阅读", count: 4, itemPoints: [4, 4, 3, 3], hasPassage: true },
        ],
      },
      {
        id: "s_chn_writing",
        type: "writing",
        title: "写作",
        groups: [{ id: "g_writing", count: 1, points: 50 }],
      },
    ],
  },
];
