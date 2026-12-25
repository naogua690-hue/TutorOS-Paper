import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import {
  applySectionExclusions,
  BLUEPRINT_SOURCE_LABELS,
  buildAuthoringBundle,
  buildBatchRepairPrompt,
  buildRepairPrompt,
  compilePaperSpec,
  externalAiAttributionHint,
  fixUnnumberedWritingLocally,
  formatBlueprintChipLabel,
  planBatches,
  RECONCILE_STATUS_LABELS,
  recommendRepairScope,
  reconcileDocument,
} from "../src/authoring/index.ts";
import { mergeFollowupRequirement, promptRequirement } from "../src/prompt.ts";
import { parsePasteTextOffline } from "../src/parser.ts";

test("M1: Wenzhou Grade-8 English final with Zhongkao types compiles exact 100pt/61Q blueprint with zero protocol leakage", () => {
  const bundle = buildAuthoringBundle({
    subjectId: "english",
    grade: "八年级上",
    region: "浙江温州",
    edition: "外研版",
    mode: "综合试卷",
    requirement: "现在需要一个初二英语的期末试卷模拟 要求阅读理解d篇是科技类文章 其他题型跟中考类型一致",
  });

  // 1. Structure & computed totals
  assert.equal(bundle.spec.blueprintSource?.id, "zhejiang.english.zhongkao_written");
  assert.equal(bundle.spec.blueprintSource?.status, "verified");
  assert.equal(bundle.summary.isCompleteSpec, true);
  assert.equal(bundle.summary.totalQuestions, 61);
  assert.equal(bundle.summary.totalPoints, 100);
  assert.deepEqual(
    bundle.spec.sections.map((s) => s.type),
    ["reading", "task_reading", "cloze", "word_bank", "fill", "grammar", "writing"],
  );

  // 2. Reading D requirement attached precisely to group D
  const readingD = bundle.spec.sections[0].groups.find((g) => g.id === "g_reading_d");
  assert.ok(readingD?.requirements?.some((r) => r.includes("科技类")));

  // 3. Grade-8 上 scope guardrail separated from Zhongkao structure (locks present perfect, passive, attributive clause)
  assert.ok(bundle.spec.scope?.forbiddenTopics?.some((t) => t.includes("现在完成时")));
  assert.ok(bundle.spec.scope?.forbiddenTopics?.some((t) => t.includes("过去完成时")));
  assert.ok(bundle.spec.scope?.forbiddenTopics?.some((t) => t.includes("被动语态")));
  assert.ok(bundle.spec.scope?.forbiddenTopics?.some((t) => t.includes("定语从句")));
  assert.ok(bundle.spec.scope?.notes?.some((n) => n.includes("八年级上已学")));

  // 4. External prompt: pure plain text, ZERO backend JSON/cross-subject/math-formula/voice leaks
  assert.doesNotMatch(bundle.externalPrompt, /section\.points|JSON 英文引语|600字作文|轻绳|病句|动词时态与语态|数学公式用 \$/);
  assert.match(bundle.externalPrompt, /全卷共 61 小题，满分 100 分/);
  assert.match(bundle.externalPrompt, /\[完形填空\]/);
  assert.match(bundle.externalPrompt, /试卷结束/);
  assert.match(bundle.externalPrompt, /粘贴回 TutorOS Paper/);

  // 5. API prompt generated from same spec: has JSON output contract + numbering ranges + ZERO plain-text markers
  assert.match(bundle.apiPrompt, /目标总量：61 小题，100 分/);
  assert.match(bundle.apiPrompt, /第 1–15 题/);
  assert.match(bundle.apiPrompt, /【四、JSON 输出契约/);
  assert.doesNotMatch(bundle.apiPrompt, /用「材料：」「材料结束」|粘贴回 TutorOS Paper/);
});

test("M1: incomplete free-form request stays lightweight (no forced form) and reconciles as free_edit", () => {
  const bundle = buildAuthoringBundle({
    subjectId: "english",
    grade: "八年级上",
    requirement: "给我出一些一般过去时与过去进行时的辨析题",
  });

  assert.equal(bundle.spec.sections.length, 0);
  assert.equal(bundle.summary.isCompleteSpec, false);
  assert.equal(bundle.summary.totalQuestions, null);

  const parsed = parsePasteTextOffline(
    "标题：时态辨析\n大题：填空题 | 填空题 | 2\n说明：填空。\n1. He ____ (read) when I called.\n答案：was reading\n解析：过去进行时。",
    { subject_id: "english" },
  );
  const rec = reconcileDocument(parsed.draft, bundle.spec);
  assert.equal(rec.status, "free_edit");
});

test("M1: high-confidence exclusion removes writing section cleanly", () => {
  const { spec, summary } = compilePaperSpec({
    subjectId: "english",
    grade: "八年级上",
    region: "浙江温州",
    mode: "综合试卷",
    requirement: "按浙江中考题型出期末模拟，作文先不要",
  });

  assert.equal(spec.sections.some((s) => s.type === "writing"), false);
  assert.equal(summary.totalQuestions, 60);
  assert.equal(summary.totalPoints, 80);
});

test("M1: unequal itemPoints and targetTotal conflict are computed accurately", () => {
  const { summary } = compilePaperSpec({
    subjectId: "math",
    requirement: "压轴综合训练",
    targetTotal: 20,
    explicitSections: [
      {
        id: "s1",
        type: "solution",
        title: "解答题",
        groups: [{ id: "g1", count: 3, itemPoints: [3, 5, 8] }],
      },
    ],
  });

  assert.equal(summary.totalQuestions, 3);
  assert.equal(summary.totalPoints, 16);
  assert.ok(summary.targetTotalConflict?.includes("20"));
  assert.ok(summary.targetTotalConflict?.includes("16"));
});

test("M1: tense-drill cloze skips generic lexical-context cloze restriction", () => {
  const bundle = buildAuthoringBundle({
    subjectId: "english",
    requirement: "出一篇专门考查动词时态的语法专项完形",
    explicitSections: [
      { id: "s1", type: "cloze", groups: [{ id: "g1", count: 10, points: 1, hasPassage: true }] },
    ],
  });
  assert.equal(bundle.methods.some((m) => m.id === "english.cloze.context"), false);
});

test("M1: Reconciler catches shrunken cloze & unnumbered writing and never marks incomplete paper as complete", () => {
  const { spec, summary } = compilePaperSpec({
    subjectId: "english",
    grade: "八年级上",
    requirement: "完形加作文",
    explicitSections: [
      { id: "s_cloze", type: "cloze", title: "完形填空", groups: [{ id: "g1", count: 15, points: 1, hasPassage: true }] },
      { id: "s_writing", type: "writing", title: "书面表达", groups: [{ id: "g2", count: 1, points: 20 }] },
    ],
  });

  const brokenText = [
    "标题：残缺模拟卷",
    "大题：完形填空 | 完形填空 | 1",
    "说明：阅读短文。",
    "材料：",
    "Tom (1)____ to school and (2)____ happy.",
    "材料结束",
    "1. (1)",
    "A. go",
    "B. goes",
    "答案：B",
    "解析：三单。",
    "2. (2)",
    "A. is",
    "B. are",
    "答案：A",
    "解析：单数。",
    "组结束",
    "大题：书面表达 | 书面表达 | 20",
    "说明：请写一篇80词左右的英文短文介绍你的周末。",
    "评分：内容完整；语言流畅",
    "答案：Last weekend I visited my grandparents.",
    "解析：注意一般过去时。",
    "试卷结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(brokenText, { subject_id: "english" });
  const rec = reconcileDocument(parsed.draft, spec);

  assert.equal(rec.status, "incomplete_draft");
  assert.ok(rec.issues.some((i) => i.kind === "structural_shortage" && i.sectionId === "s_cloze"));
  assert.ok(rec.issues.some((i) => i.kind === "format_fixable" && i.sectionId === "s_writing" && i.canLocalFix));

  // Repair scope & prompt
  const scopeAdvice = recommendRepairScope("word_bank");
  assert.equal(scopeAdvice.recommended, "group");
  assert.ok(scopeAdvice.warning);

  const repairPrompt = buildRepairPrompt(spec, summary, {
    id: "rep_1",
    specId: spec.id,
    specRevision: spec.revision,
    scope: "group",
    targetSectionId: "s_cloze",
    reason: "预计 15 题，实际仅 2 题",
    createdAt: "2026-12-25T00:00:00Z",
  });
  assert.match(repairPrompt, /题号范围：1—15/);
  assert.match(repairPrompt, /大题：完形填空 \| 完形填空 \| 1/);
  assert.doesNotMatch(repairPrompt, /试卷结束|每题分值/);

  const batchRepair = buildBatchRepairPrompt(spec, summary, ["s_cloze", "s_writing"]);
  assert.match(batchRepair, /2 个缺失或题量不足的大题/);
  assert.match(batchRepair, /试卷结束/);
});

test("M1: deterministic batch planner splits 61-question Zhejiang exam cleanly without splitting sections", () => {
  const { spec, summary } = compilePaperSpec({
    subjectId: "english",
    grade: "八年级上",
    region: "浙江温州",
    mode: "综合试卷",
    requirement: "初二期末模拟，题型跟中考一致",
  });

  const batches = planBatches(spec, summary, 25);
  assert.ok(batches.length >= 2 && batches.length <= 4);
  const sumQ = batches.reduce((s, b) => s + b.expectedQuestions, 0);
  const sumPts = batches.reduce((s, b) => s + b.expectedPoints, 0);
  assert.equal(sumQ, 61);
  assert.equal(sumPts, 100);
  assert.equal(batches[0].startNo, 1);
  assert.equal(batches[batches.length - 1].endNo, 61);
});

test("M1: shared dual-parser tolerance fixtures pass in TypeScript parser", () => {
  const fixturePath = resolve(process.cwd(), "contracts/authoring-fixtures/parser_tolerance.json");
  const fixtures = JSON.parse(readFileSync(fixturePath, "utf-8")) as Array<{
    id: string;
    raw: string;
    expected_title: string;
    expected_question_count: number;
    expected_unparsed_count: number;
  }>;

  for (const fx of fixtures) {
    const parsed = parsePasteTextOffline(fx.raw, { subject_id: "english" });
    assert.equal(parsed.draft.meta.title, fx.expected_title, `fixture ${fx.id} title`);
    assert.equal(parsed.summary.question_count, fx.expected_question_count, `fixture ${fx.id} count`);
    assert.equal(parsed.summary.unparsed_count, fx.expected_unparsed_count, `fixture ${fx.id} unparsed`);
  }
});

test("M2: applySectionExclusions updates totals, prompts, and transitions cleanly to free mode", () => {
  const base = buildAuthoringBundle({
    subjectId: "english",
    grade: "八年级上",
    region: "浙江温州",
    edition: "外研版",
    mode: "综合试卷",
    requirement: "初二英语期末模拟，其他题型跟中考类型一致",
  });
  assert.equal(base.summary.totalQuestions, 61);
  assert.equal(base.summary.totalPoints, 100);
  assert.equal(BLUEPRINT_SOURCE_LABELS[base.spec.blueprintSource!.status], "已核实");
  assert.equal(RECONCILE_STATUS_LABELS.incomplete_draft, "未完成草稿");

  const writingSec = base.spec.sections.find((s) => s.type === "writing")!;
  const noWriting = applySectionExclusions(base, [writingSec.id]);
  assert.equal(noWriting.summary.totalQuestions, 60);
  assert.equal(noWriting.summary.totalPoints, 80);
  assert.equal(noWriting.spec.blueprintSource?.status, "teacher_explicit");
  assert.match(noWriting.externalPrompt, /全卷共 60 小题，满分 80 分/);
  assert.match(noWriting.apiPrompt, /目标总量：60 小题，80 分/);

  const readingChip = formatBlueprintChipLabel(noWriting.summary.sections[0]);
  assert.match(readingChip, /15题\/30分/);

  const allExcluded = applySectionExclusions(
    base,
    base.spec.sections.map((s) => s.id),
  );
  assert.equal(allExcluded.spec.sections.length, 0);
  assert.equal(allExcluded.summary.totalQuestions, null);
});

test("M2: promptRequirement and mergeFollowupRequirement handle v2 externalPrompt marker cleanly", () => {
  const base = buildAuthoringBundle({
    subjectId: "english",
    grade: "八年级上",
    region: "浙江温州",
    mode: "综合试卷",
    requirement: "初二英语期末模拟",
  });
  const req = promptRequirement(base.externalPrompt);
  assert.equal(req.value, "初二英语期末模拟");
  const updated = req.update("初二英语期末模拟，阅读D篇考科技");
  assert.match(updated, /【本次教师原话（最高优先）】初二英语期末模拟，阅读D篇考科技/);
  const merged = mergeFollowupRequirement(updated, "老师补充：难度适中", "english");
  assert.match(merged, /老师补充：难度适中/);
});

test("M2: fixUnnumberedWritingLocally turns unnumbered writing into formal question idempotently", () => {
  const { spec } = compilePaperSpec({
    subjectId: "english",
    grade: "八年级上",
    requirement: "完形加作文",
    explicitSections: [
      { id: "s_cloze", type: "cloze", title: "完形填空", groups: [{ id: "g1", count: 15, points: 1, hasPassage: true }] },
      { id: "s_writing", type: "writing", title: "书面表达", groups: [{ id: "g2", count: 1, points: 20 }] },
    ],
  });

  const brokenText = [
    "标题：八年级英语期末模拟卷",
    "大题：完形填空 | 完形填空 | 1",
    "说明：阅读短文。",
    "材料：",
    "Tom (1)____ to school, (2)____ his teacher, (3)____ books, (4)____ lunch and (5)____ home.",
    "材料结束",
    "1. (1)", "A. go", "B. goes", "答案：B", "解析：三单。",
    "2. (2)", "A. meet", "B. meets", "答案：B", "解析：三单。",
    "3. (3)", "A. read", "B. reads", "答案：B", "解析：三单。",
    "4. (4)", "A. eat", "B. eats", "答案：B", "解析：三单。",
    "5. (5)", "A. walk", "B. walks", "答案：B", "解析：三单。",
    "组结束",
    "大题：书面表达 | 书面表达 | 20",
    "说明：请以 My Weekend 为题写一篇80词左右的英文短文。",
    "评分：内容完整；语言流畅；语法正确",
    "答案：Last weekend I visited my grandparents and helped them clean the garden.",
    "解析：使用一般过去时。",
    "试卷结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(brokenText, { subject_id: "english" });
  const beforeRec = reconcileDocument(parsed.draft, spec);
  assert.equal(beforeRec.status, "incomplete_draft");
  const writingIssue = beforeRec.issues.find((i) => i.kind === "format_fixable" && i.sectionId);
  assert.ok(writingIssue?.sectionId);

  const writingDocSec = parsed.draft.sections.find((s) => s.section_type === "writing")!;
  const fixed1 = fixUnnumberedWritingLocally(parsed.draft, writingDocSec.id, 20);
  assert.equal(fixed1.changed, true);

  const afterRec = reconcileDocument(fixed1.doc, spec);
  assert.equal(afterRec.issues.some((i) => i.kind === "format_fixable"), false);
  assert.equal(afterRec.actualQuestions, 6);
  assert.equal(afterRec.status, "incomplete_draft"); // cloze still has 5/15 shortage

  // Idempotent on second run
  const fixed2 = fixUnnumberedWritingLocally(fixed1.doc, writingDocSec.id, 20);
  assert.equal(fixed2.changed, false);
});

test("M3: parser recovers external AI omitted 材料结束, collapsed answers, 每题N分, and chat-list numbered options", () => {
  const messyExternal = [
    "标题：外部AI容错实测卷",
    "大题：阅读理解 | 选择题 | 每题2分",
    "材料：",
    "Hello world! The library opens at 10:00 a.m.",
    "1. When does it open?",
    "2. A. 9:00",
    "3. B. 10:00",
    "答案：B",
    "组结束",
    "大题：词汇运用A 选词填空 | 填空 | 每题1分",
    "备选词：help, friend, run",
    "材料：",
    "My (2)____ often (3)____ me.",
    "答案：2.friend | 3.helps",
    "组结束",
    "大题：书面表达 | 写作 | 20分",
    "说明：4. 请写一封英文邮件介绍你的周末。",
    "参考范文：Dear Tony, I enjoy reading and playing basketball on weekends.",
    "试卷结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(messyExternal, { subject_id: "english" });
  assert.equal(parsed.summary.question_count, 4);
  assert.equal(parsed.draft.sections.length, 3);
  assert.equal(parsed.draft.sections[0].section_type, "reading");
  assert.equal(parsed.draft.sections[0].score_each, 2);
  assert.equal(parsed.draft.sections[0].groups[0].questions[0].options.length, 2);
  assert.equal(parsed.draft.sections[1].section_type, "word_bank");
  assert.equal(parsed.draft.sections[1].groups[0].questions.length, 2);
  assert.ok(parsed.draft.sections[1].groups[0].passage_body.includes("备选词："));
  assert.equal(parsed.draft.sections[2].section_type, "writing");
  assert.equal(parsed.draft.sections[2].score_each, 20);
  assert.ok(parsed.warnings.some((w) => w.code === "passage_auto_closed"));
});

test("M3: Zhejiang blueprints, method cards, and taskTier work across all 5 subjects including aliases", () => {
  const cases = [
    { subjectId: "english", expectedPts: 100, expectedQ: 61, expectedRule: "阅读理解" },
    { subjectId: "math", expectedPts: 120, expectedQ: 24, expectedRule: "LaTeX" },
    { subjectId: "zj_science", expectedPts: 160, expectedQ: 32, expectedRule: "控制变量法" },
    { subjectId: "science", expectedPts: 160, expectedQ: 32, expectedRule: "控制变量法" },
    { subjectId: "chinese", expectedPts: 120, expectedQ: 20, expectedRule: "多音字" },
    { subjectId: "zj_social", expectedPts: 100, expectedQ: 30, expectedRule: "正确政治方向" },
    { subjectId: "social", expectedPts: 100, expectedQ: 30, expectedRule: "正确政治方向" },
  ];
  for (const c of cases) {
    // Mirror Start.tsx authoringInput when teacher selects 综合试卷 + 浙江温州 with empty requirement
    const bundle = buildAuthoringBundle({
      subjectId: c.subjectId,
      grade: "八年级上",
      region: "浙江温州",
      mode: "综合试卷",
      examType: "综合试卷",
      requirement: "",
    });
    assert.equal(bundle.summary.totalPoints, c.expectedPts, `${c.subjectId} totalPoints`);
    assert.equal(bundle.summary.totalQuestions, c.expectedQ, `${c.subjectId} totalQuestions`);
    assert.equal(bundle.taskTier.tier, "strong_reasoning", `${c.subjectId} taskTier`);
    assert.ok(bundle.externalPrompt.includes(c.expectedRule), `${c.subjectId} method rule`);
  }

  const hardScienceQuiz = buildAuthoringBundle({
    subjectId: "zj_science",
    grade: "八年级上",
    mode: "专项训练",
    requirement: "出3道实验探究题",
  });
  assert.equal(hardScienceQuiz.taskTier.tier, "strong_reasoning");

  const lightBundle = buildAuthoringBundle({
    subjectId: "math",
    grade: "八年级上",
    mode: "随堂小测",
    requirement: "出5道勾股定理基础计算题",
  });
  assert.equal(lightBundle.taskTier.tier, "light");
});

test("M3 P1: all 5 subjects (incl. aliases) emit grade-locked scope & forbiddenTopics into both prompts across 7a-9b", () => {
  const g8aChecks = [
    {
      subjectId: "english",
      mustForbid: ["现在完成时", "被动语态", "定语从句"],
      mustNote: "八年级上",
    },
    {
      subjectId: "math",
      mustForbid: ["二次函数", "圆的性质", "锐角三角函数", "反比例函数", "相似三角形", "一元二次方程"],
      mustUnit: "一次函数",
      mustNote: "八年级上册",
    },
    {
      subjectId: "science",
      mustForbid: ["酸碱盐", "电功电功率", "功与机械能", "遗传与进化"],
      mustUnit: "电路探秘",
      mustNote: "八年级上册",
    },
    {
      subjectId: "zj_science",
      mustForbid: ["酸碱盐", "电功电功率", "功与机械能", "遗传与进化"],
      mustUnit: "水和水的溶液",
      mustNote: "八年级上册",
    },
    {
      subjectId: "chinese",
      mustForbid: ["八年级下册及九年级课内未学文言篇目", "议论文深度套路"],
      mustUnit: "说明文阅读",
      mustNote: "八年级上册",
    },
    {
      subjectId: "social",
      mustForbid: ["八下宪法专章", "九年级中国特色社会主义建设"],
      mustUnit: "中国近代史",
      mustNote: "八年级上册",
    },
    {
      subjectId: "zj_social",
      mustForbid: ["八下宪法专章", "九年级中国特色社会主义建设"],
      mustUnit: "道德与法治八上",
      mustNote: "八年级上册",
    },
  ];

  for (const item of g8aChecks) {
    const bundle = buildAuthoringBundle({
      subjectId: item.subjectId,
      grade: "八年级上",
      region: "浙江温州",
      mode: "综合试卷",
      examType: "综合试卷",
      requirement: "",
    });
    const forbidden = bundle.spec.scope?.forbiddenTopics ?? [];
    const notes = bundle.spec.scope?.notes ?? [];
    assert.ok(forbidden.length > 0, `${item.subjectId} 8a forbiddenTopics should be non-empty`);
    assert.ok(notes.some((n) => n.includes(item.mustNote)), `${item.subjectId} 8a notes`);
    if (item.mustUnit) {
      assert.ok(
        (bundle.spec.scope?.units ?? []).some((u) => u.includes(item.mustUnit!)),
        `${item.subjectId} 8a units`,
      );
    }
    for (const kw of item.mustForbid) {
      assert.ok(
        forbidden.some((t) => t.includes(kw)),
        `${item.subjectId} 8a missing forbidden keyword: ${kw}`,
      );
      assert.ok(
        bundle.externalPrompt.includes(kw),
        `${item.subjectId} externalPrompt missing forbidden keyword: ${kw}`,
      );
      assert.ok(
        bundle.apiPrompt.includes(kw),
        `${item.subjectId} apiPrompt missing forbidden keyword: ${kw}`,
      );
    }
    // Verify Section 1 injection in both prompts
    const extSec1 = bundle.externalPrompt.split("【二、")[0];
    const apiSec1 = bundle.apiPrompt.split("【二、")[0];
    assert.match(extSec1, /学段边界：/, `${item.subjectId} externalPrompt sec1 missing 学段边界`);
    assert.match(extSec1, /严禁超纲语法\/知识点：/, `${item.subjectId} externalPrompt sec1 missing 严禁超纲`);
    assert.match(apiSec1, /学段边界：/, `${item.subjectId} apiPrompt sec1 missing 学段边界`);
    assert.match(apiSec1, /严禁超纲语法\/知识点：/, `${item.subjectId} apiPrompt sec1 missing 严禁超纲`);
  }

  // Cover all 6 junior-high semesters across all 5 subjects (including aliases) with zero empty locks
  const semesters = ["七年级上", "七年级下", "八年级上", "八年级下", "九年级上", "九年级下"];
  const subjects = ["english", "math", "science", "zj_science", "chinese", "social", "zj_social"];
  for (const subj of subjects) {
    for (const grade of semesters) {
      const { spec } = compilePaperSpec({
        subjectId: subj,
        grade,
        requirement: "",
      });
      assert.ok(
        (spec.scope?.forbiddenTopics?.length ?? 0) > 0,
        `${subj} ${grade} must have non-empty forbiddenTopics`,
      );
      assert.ok(
        (spec.scope?.notes?.length ?? 0) > 0,
        `${subj} ${grade} must have non-empty scope.notes`,
      );
      if (subj !== "english") {
        assert.ok(
          (spec.scope?.units?.length ?? 0) > 0,
          `${subj} ${grade} must have default learned units`,
        );
      }
    }
  }

  // Explicit teacher units override defaults; forbidden grade mentioned in requirement does not override grade
  const customMath = compilePaperSpec({
    subjectId: "math",
    grade: "八年级上",
    units: ["一次函数基础"],
    requirement: "严禁出现九年级下内容",
  });
  assert.deepEqual(customMath.spec.scope?.units, ["一次函数基础"]);
  assert.ok(customMath.spec.scope?.forbiddenTopics?.some((t) => t.includes("二次函数")));
});

test("M3 P2-1: externalAiAttributionHint matches actual Start.tsx reconcile button names", () => {
  const hint = externalAiAttributionHint(2);
  assert.ok(hint.includes("复制该模块重做指令"));
  assert.ok(hint.includes("一键复制全部重做指令"));
  assert.equal(hint.includes("一键复制补全指令"), false);
  assert.equal(externalAiAttributionHint(0), "");
});

test("M4 L1: universal primary (1-6) / junior (7-9) / senior (10-12) stage hard ceilings inject cross-stage prohibitions when L2 unit card is absent", () => {
  // Primary 1-6: no L2 unit card -> automatic primary ceiling
  const p3Math = buildAuthoringBundle({
    subjectId: "math",
    grade: "三年级",
    requirement: "两位数乘法练习",
  });
  assert.equal(p3Math.spec.scope?.stage, "primary");
  assert.ok(p3Math.spec.scope?.notes?.some((n) => n.includes("小学阶段（1–6年级）")));
  assert.ok(p3Math.spec.scope?.forbiddenTopics?.some((t) => t.includes("二次函数")));
  assert.ok(p3Math.externalPrompt.split("【二、")[0].includes("小学阶段（1–6年级）"));
  assert.ok(p3Math.apiPrompt.split("【二、")[0].includes("小学阶段（1–6年级）"));

  // Junior 7-9 without L2 unit card (e.g., physics or unspecified junior semester) -> automatic junior ceiling
  const jPhysics = buildAuthoringBundle({
    subjectId: "physics",
    grade: "八年级",
    requirement: "力学基础测验",
  });
  assert.equal(jPhysics.spec.scope?.stage, "junior");
  assert.ok(jPhysics.spec.scope?.notes?.some((n) => n.includes("初中阶段（7–9年级）")));
  assert.ok(jPhysics.spec.scope?.forbiddenTopics?.some((t) => t.includes("牛顿第二定律")));
  assert.ok(jPhysics.externalPrompt.includes("牛顿第二定律"));
  assert.ok(jPhysics.apiPrompt.includes("牛顿第二定律"));

  // Senior 10-12: no L2 unit card -> automatic senior ceiling
  const s1Math = buildAuthoringBundle({
    subjectId: "math",
    grade: "高一",
    requirement: "函数单调性与奇偶性练习",
  });
  assert.equal(s1Math.spec.scope?.stage, "senior");
  assert.ok(s1Math.spec.scope?.notes?.some((n) => n.includes("普通高中课程标准（10–12年级）")));
  assert.ok(s1Math.spec.scope?.forbiddenTopics?.some((t) => t.includes("大学微积分")));
  assert.ok(s1Math.externalPrompt.includes("大学微积分"));
  assert.ok(s1Math.apiPrompt.includes("大学微积分"));
});

test("M4 L2: english 7a-9b units and zj_social geography units are complete while preserving notes & forbiddenTopics", () => {
  const semesters = ["七年级上", "七年级下", "八年级上", "八年级下", "九年级上", "九年级下"];
  for (const grade of semesters) {
    const eng = compilePaperSpec({ subjectId: "english", grade, requirement: "" });
    assert.ok(
      (eng.spec.scope?.units?.length ?? 0) >= 5,
      `english ${grade} should have >=5 default units`,
    );
    assert.ok(
      (eng.spec.scope?.forbiddenTopics?.length ?? 0) > 0,
      `english ${grade} should preserve forbiddenTopics`,
    );
    assert.ok(
      (eng.spec.scope?.notes?.length ?? 0) > 0,
      `english ${grade} should preserve notes`,
    );

    const soc = compilePaperSpec({ subjectId: "zj_social", grade, requirement: "" });
    assert.ok(
      (soc.spec.scope?.units ?? []).some((u) => u.includes("地理")),
      `zj_social ${grade} should include geography module unit`,
    );
    assert.ok(
      (soc.spec.scope?.forbiddenTopics?.length ?? 0) > 0,
      `zj_social ${grade} should preserve forbiddenTopics`,
    );
    assert.ok(
      (soc.spec.scope?.notes?.length ?? 0) > 0,
      `zj_social ${grade} should preserve notes`,
    );
  }
});

test("M4 L3: scopeOverride compiles into Section 1 of both prompts and scans custom forbidden keywords in zero-token advisory", () => {
  const bundle = buildAuthoringBundle({
    subjectId: "math",
    grade: "八年级上",
    region: "浙江温州",
    mode: "综合试卷",
    examType: "综合试卷",
    requirement: "",
    scopeOverride: {
      selectedUnits: ["三角形与全等", "一次函数基础"],
      extraForbiddenTopics: ["坐标系旋转", "韦达定理"],
      focusNote: "侧重全等三角形辅助线入门，暂不考动点综合",
    },
  });

  assert.deepEqual(bundle.spec.scope?.units, ["三角形与全等", "一次函数基础"]);
  assert.ok(bundle.spec.scope?.forbiddenTopics?.includes("坐标系旋转"));
  assert.ok(bundle.spec.scope?.forbiddenTopics?.includes("韦达定理"));
  assert.deepEqual(bundle.spec.scope?.customForbiddenTopics, ["坐标系旋转", "韦达定理"]);
  assert.equal(bundle.spec.scope?.focusNote, "侧重全等三角形辅助线入门，暂不考动点综合");

  const extSec1 = bundle.externalPrompt.split("【二、")[0];
  const apiSec1 = bundle.apiPrompt.split("【二、")[0];
  for (const sec1 of [extSec1, apiSec1]) {
    assert.ok(sec1.includes("考查单元：三角形与全等、一次函数基础"));
    assert.ok(sec1.includes("坐标系旋转"));
    assert.ok(sec1.includes("韦达定理"));
    assert.ok(sec1.includes("重点考查备注：侧重全等三角形辅助线入门，暂不考动点综合"));
  }

  // Zero-token reconcile advisory detects custom forbidden keywords
  const docWithForbidden = parsePasteTextOffline(
    [
      "标题：八上数学测试",
      "大题：选择题 | 选择题 | 3",
      "1. 利用韦达定理求两根之和，下列正确的是（ ）",
      "A. 1",
      "B. 2",
      "C. 3",
      "D. 4",
      "答案：A",
      "解析：略。",
      "试卷结束",
    ].join("\n"),
    { subject_id: "math" },
  );
  const rec = reconcileDocument(docWithForbidden.draft, bundle.spec);
  assert.ok(
    (rec.advisories ?? []).some(
      (a) => a.code === "suspected_out_of_scope" && a.message.includes("韦达定理"),
    ),
    "reconcile advisories must flag custom forbidden keyword hit",
  );
});

test("Attempt 7 P1-2: apiPrompt declares per-question question.points and question.points ?? section.points total rule", () => {
  for (const subjectId of ["math", "science"] as const) {
    const bundle = buildAuthoringBundle({
      subjectId,
      grade: "八年级上",
      region: "浙江温州",
      mode: "综合试卷",
      examType: "综合试卷",
      requirement: "",
    });
    assert.match(bundle.apiPrompt, /严禁填整大题总分/);
    assert.match(bundle.apiPrompt, /可选数值字段 points（同一大题内各小题分值不等时必填/);
    assert.match(bundle.apiPrompt, /question\.points \?\? section\.points/);
    assert.doesNotMatch(bundle.externalPrompt, /question\.points \?\? section\.points/);
  }
});

test("Attempt 8 P2: all-subject apiPrompt uses subject-agnostic JSON string quote rule without 英文引语", () => {
  const subjects = ["english", "math", "science", "zj_science", "chinese", "social", "zj_social"] as const;
  for (const subjectId of subjects) {
    const bundle = buildAuthoringBundle({
      subjectId,
      grade: "八年级上",
      region: "浙江温州",
      mode: "综合试卷",
      examType: "综合试卷",
      requirement: "",
    });
    assert.doesNotMatch(bundle.apiPrompt, /英文引语/, `${subjectId} apiPrompt must not contain 英文引语`);
    assert.match(
      bundle.apiPrompt,
      /JSON 字符串内引语使用单引号或转义 \\"/,
      `${subjectId} apiPrompt must contain generic JSON string quote rule`,
    );
  }
});

test("Attempt 9 Fix 2: externalPrompt includes variable-points plain-text contract and parses back exact per-question points", () => {
  for (const subjectId of ["english", "math", "science", "chinese", "zj_social"] as const) {
    const bundle = buildAuthoringBundle({
      subjectId,
      grade: "八年级上",
      region: "浙江温州",
      mode: "综合试卷",
      examType: "综合试卷",
      requirement: "",
    });
    assert.match(bundle.externalPrompt, /严禁填整大题总分/, `${subjectId} externalPrompt missing section-total guard`);
    assert.match(bundle.externalPrompt, /（本题N分）/, `${subjectId} externalPrompt missing inline score syntax`);
    assert.match(bundle.externalPrompt, /分值：N/, `${subjectId} externalPrompt missing standalone score syntax`);
    assert.doesNotMatch(bundle.externalPrompt, /section\.points|question\.points/);
  }

  const pastedVariableMath = [
    "标题：浙江八上数学解答题变分回归",
    "大题：解答题 | 解答题 | 6",
    "说明：本题共8小题，共72分。",
    "17. （本题6分）解不等式组 $2x-1<3$。",
    "答案：$x<2$",
    "解析：移项得 $2x<4$。",
    "18. （本题6分）证明 $\\triangle ABC \\cong \\triangle DEF$。",
    "答案：见解析",
    "解析：SAS。",
    "19. （本题8分）求点 $P$ 坐标。",
    "答案：$(0, 1)$",
    "解析：代入即得。",
    "20. （本题8分）求线段 $DE$ 长。",
    "答案：$5$",
    "解析：等面积法。",
    "21. 求一次函数解析式。",
    "分值：10",
    "答案：$y=2x+1$",
    "解析：待定系数法。",
    "22. （本题10分）求最大利润。",
    "答案：$2280$",
    "解析：一次函数增减性。",
    "23. （本题12分）等边三角形综合探究。",
    "答案：$8$",
    "解析：全等转化。",
    "24. （本题12分）一次函数与等腰三角形压轴探究。",
    "答案：$(18, 0)$",
    "解析：分类讨论。",
    "试卷结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(pastedVariableMath, { subject_id: "math" });
  assert.equal(parsed.summary.unparsed_count, 0);
  assert.equal(parsed.summary.question_count, 8);
  const qs = parsed.draft.sections[0].groups.flatMap((g) => g.questions);
  const pts = qs.map((q) => q.points_value ?? parsed.draft.sections[0].score_each);
  assert.deepEqual(pts, [6, 6, 8, 8, 10, 10, 12, 12]);
  assert.equal(
    pts.reduce((a, b) => a + (b ?? 0), 0),
    72,
  );
  // Inline score marker must be stripped cleanly from stem
  assert.doesNotMatch(qs[0].stem, /本题6分/);
  assert.doesNotMatch(qs[7].stem, /本题12分/);
});
