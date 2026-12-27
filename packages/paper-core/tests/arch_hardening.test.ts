import assert from "node:assert/strict";
import test from "node:test";
import { parsePasteTextOffline } from "../src/parsing/parser.ts";
import { buildRepairPrompt, mergeRepairedQuestion, summarizePaperSpec, compilePaperSpec } from "../src/authoring/index.ts";
import type { PaperDocument } from "../src/types.ts";

const SAMPLE_6B_REPAIR = `大题：目标大题 | 综合 | 1
说明：作答要求
10. 微写作（20分）
秋日校园读书分享会正在进行。请以《秋日校园读书分享会》为题，写一个分享会中的具体片段。
评分要点：
1. 内容切题，中心明确（5分）
2. 场景具体，事件过程清楚（6分）
3. 描写方法运用恰当（5分）
4. 语言表达通顺规范（4分）
答案：
参考范文：
十月的午后，银杏叶把教学楼前的小路铺成金色。
我深吸一口气，翻开书，读到阿长给鲁迅买《山海经》的片段。
解析：
本文紧扣“秋日校园读书分享会”场景。
全文约300字，语言通顺。
组结束`;

test("TS parser handles unordered/multiline repair output without losing rubric, essay, or explanation", () => {
  const res = parsePasteTextOffline(SAMPLE_6B_REPAIR, { subject_id: "chinese" });
  const q = res.draft.sections[0].groups[0].questions[0];
  assert.equal(q.points_value, 20);
  assert.equal(q.rubric.length, 4);
  assert.equal(q.answers.length, 1);
  assert.ok(q.answers[0].includes("\n"));
  assert.ok(q.explanation.includes("\n"));
  const nonGroupEnd = res.draft.unparsed_blocks.filter((u) => u.raw.trim() !== "组结束");
  assert.deepEqual(nonGroupEnd, []);
});

test("TS parser extracts explicit 时长：N 分钟 header without adding unparsed blocks", () => {
  const raw = `标题：四年级下册数学随堂小测\n时长：20 分钟\n大题：计算题 | 计算 | 5\n1. 1+1=\n答案：2\n解析：直接相加\n试卷结束`;
  const res = parsePasteTextOffline(raw, { subject_id: "math" });
  assert.equal(res.draft.meta.minutes, 20);
  assert.equal(res.draft.unparsed_blocks.length, 0);
});

test("buildRepairPrompt passes through original points/section/qno when blueprint lacks section", () => {
  const { spec, summary } = compilePaperSpec({
    subject: "chinese",
    grade: "七年级",
    requirement: "微写作",
  });
  const prompt = buildRepairPrompt(
    { ...spec, sections: [] },
    { ...summary, sections: [] },
    {
      id: "rep_1",
      specId: spec.id,
      specRevision: spec.revision,
      scope: "question",
      targetSectionId: "sec_missing",
      reason: "重写作文",
      createdAt: "2026-12-27T00:00:00.000Z",
    },
    {
      originalPoints: 20,
      originalSectionTitle: "微写作",
      originalSectionType: "writing",
      originalQuestionNo: 10,
    },
  );
  assert.ok(prompt.includes("大题：微写作 | 书面表达 | 20"));
  assert.ok(prompt.includes("第 10 题（20 分）"));
});

test("mergeRepairedQuestion enforces invariants and rolls back on bad candidates", () => {
  const orig: PaperDocument = {
    schema_version: "1.0",
    meta: { id: "d1", revision: 1, version_digest: "v1", updated_at: "", title: "测试卷", subject_id: "chinese", minutes: 40, print_profile: { preset: "a4_1", show_binding_line: false } },
    sources: [],
    sections: [
      {
        id: "sec_1",
        title: "默写",
        section_type: "short_answer",
        score_each: 5,
        student_direction: "",
        groups: [
          {
            id: "grp_1",
            passage_body: "",
            media: [],
            questions: [
              { id: "q_1", qtype: "short_answer", stem: "题1", options: [], answers: ["答1"], explanation: "解1", subparts: [], rubric: [], media: [] },
            ],
          },
        ],
      },
      {
        id: "sec_2",
        title: "微写作",
        section_type: "writing",
        score_each: 20,
        student_direction: "",
        groups: [
          {
            id: "grp_2",
            passage_body: "",
            media: [],
            questions: [
              { id: "q_10", qtype: "writing", stem: "旧作文", options: [], answers: ["旧范文"], explanation: "旧解析", subparts: [], rubric: ["要点1"], media: [], points_value: 20 },
            ],
          },
        ],
      },
    ],
    unparsed_blocks: [],
  };
  const cand = parsePasteTextOffline(SAMPLE_6B_REPAIR, { subject_id: "chinese" }).draft.sections[0].groups[0].questions[0];

  const ok = mergeRepairedQuestion(orig, "q_10", cand);
  assert.equal(ok.ok, true);
  assert.equal(ok.rolledBack, false);
  assert.equal(ok.beforeTotalScore, 25);
  assert.equal(ok.afterTotalScore, 25);

  // Score drift rollback
  const drifted = { ...cand, points_value: 15 };
  const bad = mergeRepairedQuestion(orig, "q_10", drifted);
  assert.equal(bad.ok, false);
  assert.equal(bad.rolledBack, true);
  assert.deepEqual(bad.doc, orig);

  // Empty answer rollback
  const emptyAns = { ...cand, answers: [] };
  const bad2 = mergeRepairedQuestion(orig, "q_10", emptyAns);
  assert.equal(bad2.ok, false);
  assert.equal(bad2.rolledBack, true);
  assert.deepEqual(bad2.doc, orig);
});
