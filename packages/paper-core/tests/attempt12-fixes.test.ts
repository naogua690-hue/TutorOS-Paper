import test from "node:test";
import assert from "node:assert/strict";

import {
  buildAuthoringBundle,
  compilePaperSpec,
  DEFAULT_TEMPLATE_NOTICE,
  parsePasteTextOffline,
  reconcileDocument,
} from "../src/index.ts";

test("Attempt 12: reconcileDocument aggregates 4 independent reading sections into 1 blueprint reading section", () => {
  const { spec } = compilePaperSpec({
    subjectId: "english",
    grade: "八年级上",
    region: "浙江",
    mode: "综合试卷",
    examType: "中考",
    requirement: "不要任务型阅读、不要完形填空、不要选词填空、不要单词拼写、不要语法填空、不要作文",
    explicitSections: [
      {
        id: "s_reading",
        type: "reading",
        title: "阅读理解",
        groups: [
          { id: "g_a", label: "A篇", count: 3, points: 2, hasPassage: true },
          { id: "g_b", label: "B篇", count: 4, points: 2, hasPassage: true },
          { id: "g_c", label: "C篇", count: 4, points: 2, hasPassage: true },
          { id: "g_d", label: "D篇", count: 4, points: 2, hasPassage: true },
        ],
      },
    ],
  });

  const makeQs = (start: number, count: number): string => {
    const lines: string[] = [];
    for (let i = 0; i < count; i += 1) {
      const no = start + i;
      lines.push(
        `${no}. Question ${no} stem?`,
        "A. opt1",
        "B. opt2",
        "C. opt3",
        "D. opt4",
        "答案：A",
        "解析：From passage.",
      );
    }
    return lines.join("\n");
  };

  const raw = [
    "标题：八上英语阅读专练",
    "大题：阅读理解（A篇） | 阅读理解 | 2",
    "材料：",
    "Passage A text here.",
    "材料结束",
    makeQs(1, 3),
    "组结束",
    "大题：阅读理解（B篇） | 阅读理解 | 2",
    "材料：",
    "Passage B text here.",
    "材料结束",
    makeQs(4, 4),
    "组结束",
    "大题：阅读理解（C篇） | 阅读理解 | 2",
    "材料：",
    "Passage C text here.",
    "材料结束",
    makeQs(8, 4),
    "组结束",
    "大题：阅读理解（D篇） | 阅读理解 | 2",
    "材料：",
    "Passage D text here.",
    "材料结束",
    makeQs(12, 4),
    "组结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(raw, { subject_id: "english" });
  assert.equal(parsed.draft.sections.length, 4);
  const rec = reconcileDocument(parsed.draft, spec, { originalNumbers: parsed.summary.original_numbers });
  assert.equal(rec.status, "complete");
  assert.equal(rec.actualQuestions, 15);
  assert.equal(rec.expectedQuestions, 15);
  assert.equal(rec.actualPoints, 30);
  assert.equal(rec.issues.length, 0);
});

test("Attempt 12: reconcileDocument keeps Chinese 现代文阅读 and 古诗文阅读 separate across split sections", () => {
  const { spec } = compilePaperSpec({
    subjectId: "chinese",
    grade: "八年级上",
    region: "浙江",
    mode: "综合试卷",
    examType: "综合试卷",
    requirement: "",
    explicitSections: [
      {
        id: "s_modern",
        type: "reading",
        title: "现代文阅读",
        groups: [
          { id: "g_m1", label: "文学类文本阅读", count: 2, points: 4, hasPassage: true },
          { id: "g_m2", label: "非连续性文本阅读", count: 2, points: 3, hasPassage: true },
        ],
      },
      {
        id: "s_classical",
        type: "reading",
        title: "古诗文阅读",
        groups: [
          { id: "g_c1", label: "古诗词鉴赏", count: 1, points: 3, hasPassage: true },
          { id: "g_c2", label: "文言文阅读", count: 2, points: 4, hasPassage: true },
        ],
      },
    ],
  });

  const raw = [
    "标题：八上语文阅读测试",
    "大题：文学类文本阅读 | 阅读理解 | 4",
    "材料：",
    "文学短文正文。",
    "材料结束",
    "1. 赏析句子。",
    "答案：拟人手法。",
    "解析：要点。",
    "2. 概括主题。",
    "答案：亲情。",
    "解析：要点。",
    "组结束",
    "大题：非连续性文本阅读 | 阅读理解 | 3",
    "材料：",
    "实用类材料。",
    "材料结束",
    "3. 信息筛查。",
    "答案：正确理解。",
    "解析：原文。",
    "4. 归纳要点。",
    "答案：两点。",
    "解析：原文。",
    "组结束",
    "大题：古诗词鉴赏 | 阅读理解 | 3",
    "材料：",
    "山气日夕佳，飞鸟相与还。",
    "材料结束",
    "5. 赏析意境。",
    "答案：悠然自得。",
    "解析：陶渊明。",
    "组结束",
    "大题：文言文阅读 | 阅读理解 | 4",
    "材料：",
    "山川之美，古来共谈。",
    "材料结束",
    "6. 解释加点词。",
    "答案：共同。",
    "解析：课内。",
    "7. 翻译句子。",
    "答案：山川景色的美丽，自古以来就是文人雅士共同谈论的。",
    "解析：直译。",
    "组结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(raw, { subject_id: "chinese" });
  const rec = reconcileDocument(parsed.draft, spec, { originalNumbers: parsed.summary.original_numbers });
  assert.equal(rec.status, "complete");
  assert.equal(rec.issues.length, 0);
});

test("Attempt 12: TS ghost figure & ghost table single-question hard gate preserves whole paper and respects negation", () => {
  const { spec } = compilePaperSpec({
    subjectId: "zj_science",
    grade: "八年级上",
    requirement: "",
    explicitSections: [
      {
        id: "s_sa",
        type: "short_answer",
        title: "实验探究题",
        groups: [{ id: "g1", count: 4, points: 5 }],
      },
    ],
  });

  const raw = [
    "标题：幽灵图表测试",
    "大题：实验探究题 | 简答题 | 5",
    "1. 按表中条件求平均速度：\n| 时间/s | 路程/m |\n| --- | --- |\n| 1 | 5 |\n| 2 | 10 |",
    "答案：5 m/s",
    "解析：v=s/t",
    "2. 如下表所示为测力计读数，据表得出结论。",
    "答案：正比",
    "解析：缺表。",
    "3. 如图所示，求物块受到的摩擦力大小。",
    "答案：4 N",
    "解析：缺图。",
    "4. 本题纯文字描述无须配图，也不需要配表，如图所示仅为理想模型说明，求重力。",
    "答案：20 N",
    "解析：否定语境不误报。",
  ].join("\n");

  const parsed = parsePasteTextOffline(raw, { subject_id: "zj_science" });
  const rec = reconcileDocument(parsed.draft, spec, { originalNumbers: parsed.summary.original_numbers });
  // Whole paper is NOT scrapped into incomplete_draft; only Q2 & Q3 are red-flagged single-question P0
  assert.equal(rec.status, "needs_review");
  assert.deepEqual(rec.unreadyQuestionIds, ["q_2", "q_3"]);
  const tableIssue = rec.issues.find((i) => i.kind === "missing_table");
  const figIssue = rec.issues.find((i) => i.kind === "missing_diagram");
  assert.ok(tableIssue && tableIssue.severity === "P0" && tableIssue.recommendedScope === "question" && tableIssue.questionId === "q_2");
  assert.ok(figIssue && figIssue.severity === "P0" && figIssue.recommendedScope === "question" && figIssue.questionId === "q_3");
  assert.ok((rec.advisories ?? []).some((a) => a.code === "missing_table" && a.questionId === "q_2"));
  assert.ok((rec.advisories ?? []).some((a) => a.code === "missing_diagram" && a.questionId === "q_3"));
});

test("Attempt 12: TS parser canonical options dedup, Fail-Closed conflict, and subpart preservation", () => {
  // Identical duplicate A-D + extra duplicate text -> clean dedup & remap
  const dedupRaw = [
    "标题：去重测试",
    "大题：选择题 | 选择题 | 3",
    "1. 选出正确项。",
    "A. 甲",
    "B. 乙",
    "C. 丙",
    "D. 丁",
    "A. 甲",
    "B. 乙",
    "C. 丙",
    "D. 丁",
    "答案：C",
    "解析：故选C。",
    "2. 选出唯一正确项。",
    "A. 苹果",
    "B. 香蕉",
    "C. 香蕉",
    "D. 橘子",
    "E. 葡萄",
    "答案：E",
    "解析：E项正确，故选E。",
  ].join("\n");
  const dedupRes = parsePasteTextOffline(dedupRaw, { subject_id: "chinese" });
  assert.equal(dedupRes.draft.unparsed_blocks.length, 0);
  const dedupQs = dedupRes.draft.sections[0].groups.flatMap((g) => g.questions);
  const q1 = dedupQs[0];
  const q2 = dedupQs[1];
  assert.equal(q1.options.length, 4);
  assert.equal(q2.options.length, 4);
  assert.equal(q2.answers[0], "D");
  assert.ok(q2.explanation.includes("故选D"));

  // Conflicting C/D -> Fail-Closed option_conflict
  const conflictRaw = [
    "标题：冲突测试",
    "大题：选择题 | 选择题 | 3",
    "1. 选出无语病的一项。",
    "A. 甲",
    "B. 乙",
    "C. 旧丙",
    "D. 旧丁",
    "C. 新丙冲突",
    "答案：C",
    "解析：C项正确。",
  ].join("\n");
  const conflictRes = parsePasteTextOffline(conflictRaw, { subject_id: "chinese" });
  assert.ok(conflictRes.warnings.some((w) => w.code === "option_conflict"));
  const rec = reconcileDocument(conflictRes.draft, null);
  assert.ok(rec.issues.some((i) => i.kind === "option_conflict" && i.severity === "P0"));

  // Indented subparts preserved instead of flattened into stem
  const subpartRaw = [
    "标题：分问保留测试",
    "大题：实验探究题 | 简答题 | 8",
    "1. 探究凸透镜成像：",
    "  (1) 像的性质为____。（4分）",
    "  (2) 请说明调节步骤。（4分）",
    "答案：倒立缩小实像 | 移动光屏至像清晰",
    "解析：成像规律。",
  ].join("\n");
  const spRes = parsePasteTextOffline(subpartRaw, { subject_id: "zj_science" });
  assert.equal(spRes.draft.sections[0].groups[0].questions[0].subparts.length, 2);
});

test("Attempt 12: Track 2 — 2025 Zhejiang Science 8a scope, unverified default-template notices, configurable Social mix, and 11-diagram soft guidance", () => {
  // 1. 2025 Zhejiang new textbook Science 8a
  const sci8a = buildAuthoringBundle({
    subjectId: "zj_science",
    grade: "八年级上",
    region: "浙江",
    mode: "综合试卷",
    examType: "综合试卷",
    requirement: "",
  });
  const sciUnits = (sci8a.spec.scope?.units ?? []).join(" ");
  const sciForbidden = (sci8a.spec.scope?.forbiddenTopics ?? []).join(" ");
  assert.ok(sciUnits.includes("对环境的察觉"));
  assert.ok(sciUnits.includes("力与空间探索"));
  assert.ok(sciUnits.includes("压强"));
  assert.ok(sciUnits.includes("电路探秘"));
  assert.ok(sciUnits.includes("水与人类"));
  assert.ok(!sciForbidden.includes("声、光、透镜"));
  assert.ok(!sciForbidden.includes("压强"));
  assert.ok(!sciForbidden.includes("二力平衡"));
  // Blueprint is unverified -> carries default template notice
  assert.equal(sci8a.spec.blueprintSource?.templateNote, DEFAULT_TEMPLATE_NOTICE);
  assert.ok(sci8a.apiPrompt.includes(DEFAULT_TEMPLATE_NOTICE));

  // Science 7b & 8b do not conflict with new 8a
  const sci7b = compilePaperSpec({ subjectId: "science", grade: "七年级下", requirement: "" });
  assert.equal(sci7b.spec.scope?.templateNote, DEFAULT_TEMPLATE_NOTICE);
  assert.ok(!(sci7b.spec.scope?.units ?? []).some((u) => u.includes("对环境的察觉")));
  const sci8b = compilePaperSpec({ subjectId: "science", grade: "八年级下", requirement: "" });
  assert.equal(sci8b.spec.scope?.templateNote, DEFAULT_TEMPLATE_NOTICE);
  assert.ok(!(sci8b.spec.scope?.forbiddenTopics ?? []).some((f) => f.includes("对环境的察觉") || f.includes("力与空间探索")));

  // 2. Social studies configurable ratio (zero hardcoded 40/30/30)
  const socDefault = buildAuthoringBundle({
    subjectId: "zj_social",
    grade: "八年级上",
    region: "浙江",
    mode: "综合试卷",
    examType: "综合试卷",
    requirement: "",
  });
  assert.ok(!socDefault.apiPrompt.includes("40/30/30"));
  assert.ok(!socDefault.externalPrompt.includes("40/30/30"));
  assert.ok(socDefault.apiPrompt.includes("不写死固定配比"));
  assert.ok(socDefault.apiPrompt.includes(DEFAULT_TEMPLATE_NOTICE));

  const socCustom = buildAuthoringBundle({
    subjectId: "zj_social",
    grade: "八年级上",
    region: "浙江",
    mode: "综合试卷",
    examType: "综合试卷",
    requirement: "",
    socialMix: {
      historyRatio: 50,
      geographyRatio: 20,
      moralityRatio: 30,
      scopeNote: "历史侧重中国近代史，地理侧重中国地形与气候",
    },
  });
  assert.ok(socCustom.apiPrompt.includes("历史 50%"));
  assert.ok(socCustom.apiPrompt.includes("地理 20%"));
  assert.ok(socCustom.apiPrompt.includes("道德与法治 30%"));
  assert.ok(socCustom.externalPrompt.includes("历史侧重中国近代史"));

  // 3. 11 vector diagrams soft guidance in math/science/social only (no leak to english/chinese)
  const mathBundle = buildAuthoringBundle({
    subjectId: "math",
    grade: "八年级上",
    region: "浙江",
    mode: "综合试卷",
    examType: "综合试卷",
    requirement: "",
  });
  for (const kind of ["triangle", "quadrilateral", "circle", "number_line", "function", "conic", "solid_geometry", "force_diagram", "bar", "line", "pie"]) {
    assert.ok(mathBundle.apiPrompt.includes(kind), `math apiPrompt missing diagram kind ${kind}`);
  }
  assert.ok(sci8a.apiPrompt.includes("force_diagram"));
  assert.ok(sci8a.apiPrompt.includes("不支持电路图"));

  const engBundle = buildAuthoringBundle({
    subjectId: "english",
    grade: "八年级上",
    region: "浙江",
    mode: "综合试卷",
    examType: "中考",
    requirement: "",
  });
  assert.ok(!engBundle.apiPrompt.includes("force_diagram"));
  assert.ok(!engBundle.externalPrompt.includes("force_diagram"));
  assert.ok(engBundle.apiPrompt.includes("词根原形（lemma）"));
  assert.ok(engBundle.apiPrompt.includes("消耗核对模板"));
});
