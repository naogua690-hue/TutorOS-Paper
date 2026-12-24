import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import {
  buildAuthoringBundle,
  buildRepairPrompt,
  compilePaperSpec,
  planBatches,
  recommendRepairScope,
  reconcileDocument,
} from "../src/authoring/index.ts";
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

  // 3. Grade-8 scope guardrail separated from Zhongkao structure
  assert.ok(bundle.spec.scope?.forbiddenTopics?.some((t) => t.includes("过去完成时")));
  assert.ok(bundle.spec.scope?.forbiddenTopics?.some((t) => t.includes("过去将来时")));

  // 4. External prompt: pure plain text, ZERO backend JSON or cross-subject leaks
  assert.doesNotMatch(bundle.externalPrompt, /section\.points|JSON 英文引语|600字作文|轻绳|病句/);
  assert.match(bundle.externalPrompt, /全卷共 61 小题，满分 100 分/);
  assert.match(bundle.externalPrompt, /试卷结束/);
  assert.match(bundle.externalPrompt, /粘贴回 TutorOS Paper/);

  // 5. API prompt generated from same spec without plain-text return hint
  assert.match(bundle.apiPrompt, /目标总量：61 小题，100 分/);
  assert.doesNotMatch(bundle.apiPrompt, /粘贴回 TutorOS Paper/);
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
  assert.match(repairPrompt, /试卷结束/);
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
