import type { RegionSpecV2 } from "../../../types.ts";

/**
 * Verified Zhejiang Zhongkao English written structure (100 points total).
 * Structure order verified against 2025/2026 public Zhejiang provincial English written papers:
 * Part 1 Reading (30) -> Part 2 Task-based Reading (10) -> Part 3 Cloze (15)
 * -> Part 4 Vocabulary (15: 6 Chinese-cue spelling + 9 word-bank) -> Part 5 Grammar Fill (10)
 * -> Part 6 Writing (20).
 *
 * When applied to Grade 7 / Grade 8 exams ("题型与中考一致"), the engine inherits this structure
 * while keeping vocabulary and grammar strictly within the target grade's scope.
 */
export const ZHEJIANG_ENGLISH_BLUEPRINTS: RegionSpecV2[] = [
  {
    id: "zhejiang.english.zhongkao_written",
    name: "浙江中考英语笔试结构（100分）",
    region: "浙江",
    stage: "junior",
    subjectId: "english",
    examType: "中考",
    applicableYear: "2026",
    source: "浙江省统一中考英语笔试公开卷面结构核实",
    verifiedAt: "2026-12-24",
    sourceStatus: "verified",
    sections: [
      {
        id: "s_reading",
        type: "reading",
        title: "阅读理解",
        requirements: ["四篇梯度递进，覆盖应用文、记叙文、说明文等常见文体"],
        groups: [
          { id: "g_reading_a", label: "A篇", count: 3, points: 2, hasPassage: true },
          { id: "g_reading_b", label: "B篇", count: 4, points: 2, hasPassage: true },
          { id: "g_reading_c", label: "C篇", count: 4, points: 2, hasPassage: true },
          { id: "g_reading_d", label: "D篇", count: 4, points: 2, hasPassage: true },
        ],
      },
      {
        id: "s_task_reading",
        type: "task_reading",
        title: "任务型阅读",
        requirements: ["前4题为信息匹配或小标题/句子还原（五选四），第5题为开放简答（不超过15词）"],
        groups: [
          {
            id: "g_task_reading",
            label: "任务型阅读短文",
            count: 5,
            points: 2,
            hasPassage: true,
          },
        ],
      },
      {
        id: "s_cloze",
        type: "cloze",
        title: "完形填空",
        groups: [
          {
            id: "g_cloze",
            label: "完形填空短文",
            count: 15,
            points: 1,
            hasPassage: true,
          },
        ],
      },
      {
        id: "s_vocab_word_bank",
        type: "word_bank",
        title: "词汇运用（A. 选词填空）",
        requirements: ["给出 10 个备选词（9 个填入短文，含 1 个多余干扰词），用方框中所给词的适当形式填空"],
        groups: [
          {
            id: "g_word_bank",
            label: "选词填空短文",
            count: 9,
            points: 1,
            hasPassage: true,
            wordBankSize: 10,
          },
        ],
      },
      {
        id: "s_vocab_spelling",
        type: "fill",
        title: "词汇运用（B. 单词拼写）",
        requirements: ["在一篇连贯短文中根据中文提示填出正确单词形式（每空一词）"],
        groups: [
          {
            id: "g_spelling",
            label: "中文提示短文拼写",
            count: 6,
            points: 1,
            hasPassage: true,
          },
        ],
      },
      {
        id: "s_grammar",
        type: "grammar",
        title: "语法填空",
        requirements: ["无提示空通常一词，括号提示按语法需要可填多词，教师另有要求时按要求命题"],
        groups: [
          {
            id: "g_grammar",
            label: "语篇语法填空",
            count: 10,
            points: 1,
            hasPassage: true,
          },
        ],
      },
      {
        id: "s_writing",
        type: "writing",
        title: "书面表达",
        groups: [
          {
            id: "g_writing",
            label: "书面表达",
            count: 1,
            points: 20,
          },
        ],
      },
    ],
  },
];
