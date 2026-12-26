import type { RegionSpecV2 } from "../../../types.ts";

export const GENERAL_BLUEPRINTS: RegionSpecV2[] = [
  {
    id: "general.english.reading_pack",
    name: "通用英语读写小练（推荐结构）",
    region: "通用",
    subjectId: "english",
    examType: "练习",
    sourceStatus: "general",
    sections: [
      {
        id: "s1",
        type: "reading",
        title: "阅读理解",
        groups: [{ id: "g1", label: "短文阅读", count: 4, points: 2, hasPassage: true }],
      },
      {
        id: "s2",
        type: "grammar",
        title: "语法填空",
        groups: [{ id: "g2", label: "语篇语法填空", count: 10, points: 1, hasPassage: true }],
      },
      {
        id: "s3",
        type: "writing",
        title: "书面表达",
        groups: [{ id: "g3", label: "应用文写作", count: 1, points: 15 }],
      },
    ],
  },
  {
    id: "general.math.quiz",
    name: "通用理科随堂小测（推荐结构）",
    region: "通用",
    subjectId: "math",
    examType: "随堂小测",
    sourceStatus: "general",
    sections: [
      {
        id: "s1",
        type: "choice",
        title: "选择题",
        groups: [{ id: "g1", count: 4, points: 4 }],
      },
      {
        id: "s2",
        type: "fill",
        title: "填空题",
        groups: [{ id: "g2", count: 2, points: 4 }],
      },
      {
        id: "s3",
        type: "solution",
        title: "解答题",
        groups: [{ id: "g3", count: 2, points: 10 }],
      },
    ],
  },
  {
    id: "general.humanities.quiz",
    name: "通用文科综合小测（推荐结构）",
    region: "通用",
    subjectId: "chinese",
    examType: "随堂小测",
    sourceStatus: "general",
    sections: [
      {
        id: "s1",
        type: "choice",
        title: "选择题",
        groups: [{ id: "g1", count: 4, points: 3 }],
      },
      {
        id: "s2",
        type: "short_answer",
        title: "简答题",
        groups: [{ id: "g2", count: 2, points: 8 }],
      },
    ],
  },
];
