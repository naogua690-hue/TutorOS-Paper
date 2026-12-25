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
  renderApiPrompt,
  renderExternalPrompt,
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
      mustUnit: "对环境的察觉",
      mustNote: "八年级上册",
    },
    {
      subjectId: "zj_science",
      mustForbid: ["酸碱盐", "电功电功率", "功与机械能", "遗传与进化"],
      mustUnit: "力与空间探索",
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

test("Attempt 10: all 5 subjects externalPrompt avoid cross-subject math examples and formula-hint leaks", () => {
  const nonFormulaSubjects = ["english", "chinese", "zj_social", "social"] as const;
  const formulaSubjects = ["math", "science", "zj_science"] as const;

  for (const subjectId of [...nonFormulaSubjects, ...formulaSubjects]) {
    const bundle = buildAuthoringBundle({
      subjectId,
      grade: "八年级上",
      region: "浙江温州",
      mode: "综合试卷",
      examType: "综合试卷",
      requirement: "",
    });
    assert.doesNotMatch(
      bundle.externalPrompt,
      /6\/6\/8\/8\/10\/10\/12\/12/,
      `${subjectId} externalPrompt must not leak hardcoded math point tuple`,
    );
    assert.doesNotMatch(
      bundle.externalPrompt,
      /17\.\s*（本题6分）/,
      `${subjectId} externalPrompt must not leak hardcoded math Q17 example`,
    );
    assert.match(bundle.externalPrompt, /（本题N分）/, `${subjectId} externalPrompt must keep generic （本题N分） syntax`);
    assert.match(bundle.externalPrompt, /分值：N/, `${subjectId} externalPrompt must keep generic 分值：N syntax`);

    if ((nonFormulaSubjects as readonly string[]).includes(subjectId)) {
      assert.doesNotMatch(
        bundle.externalPrompt,
        /数学公式用 \$/,
        `${subjectId} externalPrompt must not leak STEM LaTeX formula hint`,
      );
    } else {
      assert.match(
        bundle.externalPrompt,
        /数学公式用 \$/,
        `${subjectId} externalPrompt must retain STEM LaTeX formula hint`,
      );
    }
  }
});

test("Attempt 10: TS parser restores variable-points （本题N分） paste-back across math, science, and chinese", () => {
  const sciencePaste = [
    "标题：浙江八上科学综合应用变分回归",
    "大题：综合应用题 | 解答题 | 6",
    "说明：本题共6小题，共40分。",
    "27. （本题6分）计算某液体密度（已知质量 $m=120\\text{g}$，体积 $V=100\\text{cm}^3$）。",
    "答案：$1.2\\text{g/cm}^3$",
    "解析：$\\rho = m/V = 1.2\\text{g/cm}^3$。",
    "28. （本题6分）求浸没在水中的铁块所受浮力（$g=10\\text{N/kg}$）。",
    "答案：$2\\text{N}$",
    "解析：$F_\\text{浮} = \\rho_\\text{水} g V_\\text{排}$。",
    "29. （本题6分）分析气压随海拔变化规律。",
    "答案：海拔越高气压越低",
    "解析：大气层密度随高度减小。",
    "30. （本题6分）简述体温调节中枢位置及散热方式。",
    "答案：下丘脑；汗液蒸发与皮肤血管舒张",
    "解析：教材八上生命活动调节。",
    "31. （本题8分）已知串联电路中 $R_1=10\\Omega$，$R_2=20\\Omega$，电源电压 $6\\text{V}$，求总电流。",
    "答案：$0.2\\text{A}$",
    "解析：$I = U/(R_1+R_2) = 0.2\\text{A}$。",
    "32. 求并联电路干路总电流与各支路电功率前导电流分配。",
    "分值：8",
    "答案：$0.6\\text{A}$",
    "解析：分别计算两支路电流再求和。",
    "试卷结束",
  ].join("\n");

  const sciParsed = parsePasteTextOffline(sciencePaste, { subject_id: "science" });
  assert.equal(sciParsed.summary.unparsed_count, 0);
  assert.equal(sciParsed.summary.question_count, 6);
  const sciQs = sciParsed.draft.sections[0].groups.flatMap((g) => g.questions);
  const sciPts = sciQs.map((q) => q.points_value ?? sciParsed.draft.sections[0].score_each);
  assert.deepEqual(sciPts, [6, 6, 6, 6, 8, 8]);
  assert.equal(sciPts.reduce((a, b) => a + (b ?? 0), 0), 40);
  assert.doesNotMatch(sciQs[0].stem, /本题6分/);
  assert.doesNotMatch(sciQs[4].stem, /本题8分/);

  const chinesePaste = [
    "标题：浙江八上语文阅读变分回归",
    "大题：非连续性文本阅读 | 阅读理解 | 3",
    "说明：阅读下面两则材料，完成第10—13题，共14分。",
    "材料：",
    "材料一：温州古建筑注重木雕工艺与防潮排水设计。",
    "材料二：数字化建档正帮助传统村落留存建筑测绘数据。",
    "材料结束",
    "10. （本题3分）下列对材料内容理解正确的一项是（ ）",
    "A. 古建筑只重视木雕装饰",
    "B. 数字化建档有助于留存测绘数据",
    "C. 传统村落无需排水设计",
    "D. 材料二否定了木雕工艺价值",
    "答案：B",
    "解析：由材料二直接可得。",
    "11. （本题3分）概括材料一中温州古建筑的两大特点。",
    "答案：木雕工艺精湛；注重防潮排水设计。",
    "解析：提取材料一关键短语。",
    "12. （本题4分）结合材料二，说明数字化建档的现实意义。",
    "答案：能够完整保存传统村落建筑测绘数据，为修缮与传承提供依据。",
    "解析：紧扣材料二核心句作答。",
    "13. 围绕“古建保护”提出两条具体可行的建议。",
    "分值：4",
    "答案：建立数字化档案；加强日常防潮修缮。",
    "解析：结合两则材料分点作答。",
    "组结束",
    "大题：文言文阅读 | 阅读理解 | 4",
    "说明：阅读下面文言短文，完成第16—19题，共14分。",
    "材料：",
    "山川之美，古来共谈。高峰入云，清流见底。",
    "材料结束",
    "16. （本题4分）解释加点词语：古来共【谈】；清流【见】底。",
    "答案：谈论；看见（露出）。",
    "解析：依据统编八上教材注释。",
    "17. （本题4分）用现代汉语翻译“高峰入云，清流见底”。",
    "答案：巍峨的山峰耸入云端，明净的溪流清澈见底。",
    "解析：落实关键词“入”“见”。",
    "18. （本题3分）选文写景的视角变化有何特点？",
    "答案：先仰视高峰，再俯视清流，高低相映。",
    "解析：由仰观到俯察。",
    "19. （本题3分）两句话抒发了作者怎样的情感？",
    "答案：表达了对自然山水的沉醉与赞美之情。",
    "解析：紧扣“山川之美，古来共谈”。",
    "组结束",
    "试卷结束",
  ].join("\n");

  const chnParsed = parsePasteTextOffline(chinesePaste, { subject_id: "chinese" });
  assert.equal(chnParsed.summary.unparsed_count, 0);
  assert.equal(chnParsed.summary.question_count, 8);
  const modernQs = chnParsed.draft.sections[0].groups.flatMap((g) => g.questions);
  const wenyanQs = chnParsed.draft.sections[1].groups.flatMap((g) => g.questions);
  assert.deepEqual(
    modernQs.map((q) => q.points_value ?? chnParsed.draft.sections[0].score_each),
    [3, 3, 4, 4],
  );
  assert.deepEqual(
    wenyanQs.map((q) => q.points_value ?? chnParsed.draft.sections[1].score_each),
    [4, 4, 3, 3],
  );
  assert.doesNotMatch(modernQs[0].stem, /本题3分/);
  assert.doesNotMatch(wenyanQs[0].stem, /本题4分/);
});

test("Attempt 11 Module A1: zero-token cross-question answer leak catches English singular/plural & Chinese leaks without stopword noise", () => {
  const { spec } = compilePaperSpec({
    subjectId: "english",
    grade: "八年级上",
    requirement: "阅读加词汇",
    explicitSections: [
      { id: "s_reading", type: "reading", title: "阅读理解", groups: [{ id: "g_r1", count: 1, points: 2, hasPassage: true }] },
      { id: "s_vocab", type: "fill", title: "词汇运用（单词拼写）", groups: [{ id: "g_v1", count: 4, points: 1 }] },
    ],
  });

  const text = [
    "标题：跨题泄答扫描测试卷",
    "大题：阅读理解 | 阅读理解 | 2",
    "材料：",
    "Modern Technology helps robots work safely in smart factories. We should protect our environment.",
    "材料结束",
    "1. What helps robots work safely?",
    "A. Technology",
    "B. Music",
    "C. Weather",
    "D. Sports",
    "答案：A",
    "解析：原文直接提及。",
    "组结束",
    "大题：词汇运用（单词拼写） | 填空题 | 1",
    "2. My uncle works in a big ____ (工厂).",
    "答案：factory",
    "解析：单数形式，与前文 factories 同词根。",
    "3. Smart ____ (机器人) can clean rooms.",
    "答案：robot",
    "解析：与前文 robots 同词根。",
    "4. They went there ____ (和) their friends.",
    "答案：with",
    "解析：常见介词停用词不应误报。",
    "5. She likes playing ____ (吉他).",
    "答案：guitar",
    "解析：前文未出现，不应误报。",
    "试卷结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(text, { subject_id: "english" });
  const rec = reconcileDocument(parsed.draft, spec, { originalNumbers: parsed.summary.original_numbers });
  const leaks = (rec.advisories ?? []).filter((a) => a.code === "cross_question_answer_leak");
  assert.equal(leaks.length, 2, `expected 2 leaks (factory & robot), got: ${JSON.stringify(leaks)}`);
  assert.ok(leaks.every((a) => a.level === "warning"));
  assert.ok(leaks.some((a) => a.message.includes("factory") && a.message.includes("阅读理解")));
  assert.ok(leaks.some((a) => a.message.includes("robot") && a.message.includes("阅读理解")));
  assert.equal(leaks.some((a) => a.message.includes("with")), false);
  assert.equal(leaks.some((a) => a.message.includes("guitar")), false);

  // Chinese cross-question answer leak check
  const zhText = [
    "标题：中文跨题泄答测试",
    "大题：现代文阅读 | 阅读理解 | 3",
    "材料：",
    "温州推进古建修缮与环境保护工作，因为市民可以共同参与。",
    "材料结束",
    "1. 材料提到的重点工作是什么？",
    "答案：古建修缮",
    "解析：略。",
    "组结束",
    "大题：字词填空 | 填空题 | 2",
    "2. 填出核心短语：____。",
    "答案：环境保护",
    "解析：前文已原词出现。",
    "3. 填出关联词：____。",
    "答案：因为",
    "解析：停用词不应误报。",
    "试卷结束",
  ].join("\n");
  const zhParsed = parsePasteTextOffline(zhText, { subject_id: "chinese" });
  const zhRec = reconcileDocument(zhParsed.draft, null);
  const zhLeaks = (zhRec.advisories ?? []).filter((a) => a.code === "cross_question_answer_leak");
  assert.equal(zhLeaks.length, 1);
  assert.ok(zhLeaks[0].message.includes("环境保护"));
});

test("Attempt 11 Module A2: reconciler intercepts numbering hijacking (regression/jump) and writing bullet-point mis-split", () => {
  const { spec } = compilePaperSpec({
    subjectId: "english",
    grade: "八年级上",
    requirement: "选择加作文",
    explicitSections: [
      { id: "s_choice", type: "choice", title: "选择题", groups: [{ id: "g_c", count: 3, points: 2 }] },
      { id: "s_writing", type: "writing", title: "书面表达", groups: [{ id: "g_w", count: 1, points: 20 }] },
    ],
  });

  // Case 1: numbering hijacking (15 -> 5 regression, and 5 -> 21 large jump)
  const hijackedText = [
    "标题：题号劫持测试卷",
    "大题：选择题 | 选择题 | 2",
    "15. Question A?",
    "A. a", "B. b", "C. c", "D. d",
    "答案：A",
    "5. Question B?",
    "A. a", "B. b", "C. c", "D. d",
    "答案：B",
    "21. Question C?",
    "A. a", "B. b", "C. c", "D. d",
    "答案：C",
    "大题：书面表达 | 书面表达 | 20",
    "22. Write an essay about your school.",
    "答案：My school is great and I love studying here with my classmates every day.",
    "试卷结束",
  ].join("\n");
  const hijackedParsed = parsePasteTextOffline(hijackedText, { subject_id: "english" });
  const hijackedRec = reconcileDocument(hijackedParsed.draft, spec, {
    originalNumbers: hijackedParsed.summary.original_numbers,
  });
  assert.equal(hijackedRec.status, "incomplete_draft");
  const numIssue = hijackedRec.issues.find((i) => i.kind === "numbering_anomaly");
  assert.ok(numIssue, "should report numbering_anomaly");
  assert.match(numIssue.message, /15 → 5/);
  assert.match(numIssue.message, /5 → 21/);

  // Case 2: writing bullet points mis-split into 61-64
  const splitWritingText = [
    "标题：写作要点误拆测试卷",
    "大题：选择题 | 选择题 | 2",
    "1. Q1", "A. a", "B. b", "C. c", "D. d", "答案：A",
    "2. Q2", "A. a", "B. b", "C. c", "D. d", "答案：B",
    "3. Q3", "A. a", "B. b", "C. c", "D. d", "答案：C",
    "大题：书面表达 | 书面表达 | 20",
    "61. 介绍活动时间与地点。", "答案：Last Sunday.",
    "62. 描述活动主要过程。", "答案：We cleaned the park.",
    "63. 谈谈你的个人感受。", "答案：I felt proud.",
    "64. 发出环保倡议。", "答案：Let us protect nature.",
    "试卷结束",
  ].join("\n");
  const splitParsed = parsePasteTextOffline(splitWritingText, { subject_id: "english" });
  const splitRec = reconcileDocument(splitParsed.draft, spec, {
    originalNumbers: splitParsed.summary.original_numbers,
  });
  assert.equal(splitRec.status, "incomplete_draft");
  const writeSplitIssue = splitRec.issues.find((i) => i.kind === "writing_split_error");
  assert.ok(writeSplitIssue, "should report writing_split_error");
  assert.equal(writeSplitIssue.expectedCount, 1);
  assert.equal(writeSplitIssue.actualCount, 4);
  assert.match(writeSplitIssue.message, /拆成了 4 道/);
});

test("Attempt 11 Module A3: both external and API prompts inject topic isolation hard constraint whenever spec has >=2 sections, even with empty methods", () => {
  // 1. All 5 Zhejiang subjects multi-section papers
  for (const subjectId of ["english", "math", "science", "chinese", "zj_social"] as const) {
    const bundle = buildAuthoringBundle({
      subjectId,
      grade: "八年级上",
      region: "浙江温州",
      mode: "综合试卷",
      examType: "综合试卷",
      requirement: "",
    });
    assert.match(bundle.externalPrompt, /主题隔离硬约束/, `${subjectId} externalPrompt missing topic isolation`);
    assert.match(bundle.apiPrompt, /主题隔离硬约束/, `${subjectId} apiPrompt missing topic isolation`);
  }

  // 2. Direct render with empty methods array still injects topic isolation whenever spec.sections.length >= 2
  const customBundle = buildAuthoringBundle({
    subjectId: "custom_subject_no_methods",
    requirement: "两道自定义大题",
    explicitSections: [
      { id: "s1", type: "custom_type_a", title: "模块一", groups: [{ id: "g1", count: 2, points: 5 }] },
      { id: "s2", type: "custom_type_b", title: "模块二", groups: [{ id: "g2", count: 2, points: 5 }] },
    ],
  });
  const emptyMethodExternal = renderExternalPrompt(customBundle.spec, customBundle.summary, []);
  const emptyMethodApi = renderApiPrompt(customBundle.spec, customBundle.summary, []);
  assert.match(emptyMethodExternal, /主题隔离硬约束/);
  assert.match(emptyMethodApi, /主题隔离硬约束/);
});
