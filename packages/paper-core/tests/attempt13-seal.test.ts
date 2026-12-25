import test from "node:test";
import assert from "node:assert/strict";

import { parsePasteTextOffline } from "../src/parser.ts";
import {
  buildAuthoringBundle,
  collectSingleQuestionGateIssues,
  hasMissingEnglishEssayScaffold,
  reconcileDocument,
} from "../src/authoring/index.ts";

test("Attempt 13: English Word bank header parsing populates group.word_bank", () => {
  const raw = [
    "标题：选词填空兼容测试",
    "大题：词汇运用A选词填空 | 选词填空 | 1",
    "材料：",
    "Word bank: month, practise, skill, strong, early, parent, choose, careful, health, before",
    "Jack wanted to get (36)____.",
    "材料结束",
    "36. 用方框中所给词的适当形式填空 (36)。",
    "答案：stronger",
    "解析：比较级。",
    "组结束",
    "试卷结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(raw, { subject_id: "english" });
  const grp = parsed.draft.sections[0].groups[0];
  assert.ok(Array.isArray(grp.word_bank));
  assert.equal(grp.word_bank?.length, 10);
  assert.equal(grp.word_bank?.[0], "month");
  assert.equal(grp.word_bank?.[9], "before");
});

test("Attempt 13: cross_question_answer_leak ignores everyday 'safe' while catching real leaks ('gift', 'different')", () => {
  const raw = [
    "标题：防泄答收紧回归测试",
    "大题：阅读理解 | 阅读理解 | 2",
    "材料：",
    "We should keep safe when crossing the street. Yesterday I bought a special gift for my friend. Every city looks different at night.",
    "材料结束",
    "1. What should we do when crossing the street?",
    "A. Keep safe",
    "B. Run fast",
    "C. Look down",
    "D. Stay still",
    "答案：A",
    "解析：原文直接提及。",
    "组结束",
    "大题：词汇运用（单词拼写） | 填空题 | 1",
    "2. Stay ____ (安全的) on the road.",
    "答案：safe",
    "解析：高频日常基础词不应误报。",
    "3. She gave me a birthday ____ (礼物).",
    "答案：gift",
    "解析：真实泄答词须捕获。",
    "4. The two pictures are ____ (不同的).",
    "答案：different",
    "解析：真实泄答词须捕获。",
    "试卷结束",
  ].join("\n");

  const parsed = parsePasteTextOffline(raw, { subject_id: "english" });
  const rec = reconcileDocument(parsed.draft, null);
  const leaks = (rec.advisories ?? []).filter((a) => a.code === "cross_question_answer_leak");
  assert.equal(leaks.some((a) => a.message.includes("safe")), false, "safe must not trigger false-positive leak");
  assert.equal(leaks.some((a) => a.message.includes("gift")), true, "gift leak must still be caught");
  assert.equal(leaks.some((a) => a.message.includes("different")), true, "different leak must still be caught");
});

test("Attempt 13: deterministic English essay scaffold missing check (P1 advisory)", () => {
  const missingStem =
    "假设你是李华，你的英国笔友Peter想了解你的健康生活习惯。词数80左右，邮件开头和结尾已给出，不计入总词数。不得出现真实姓名和校名。";
  assert.equal(hasMissingEnglishEssayScaffold(missingStem), true);

  const okStem = `${missingStem}\nDear Peter,\nI'm glad to hear from you.`;
  assert.equal(hasMissingEnglishEssayScaffold(okStem), false);

  const raw = [
    "标题：作文脚手架检查",
    "大题：书面表达 | 书面表达 | 20",
    `61. ${missingStem}`,
    "答案：Dear Peter, I am glad to tell you about my healthy habits.",
    "解析：略。",
    "试卷结束",
  ].join("\n");
  const parsed = parsePasteTextOffline(raw, { subject_id: "english" });
  const rec = reconcileDocument(parsed.draft, null);
  const scaffoldAdv = (rec.advisories ?? []).filter((a) => a.code === "essay_scaffold_missing");
  assert.equal(scaffoldAdv.length, 1);
  assert.equal(scaffoldAdv[0].level, "warning");
  assert.equal(scaffoldAdv[0].questionNo, 1);
});

test("Attempt 13: collectSingleQuestionGateIssues exports P0 unready items for Workspace blocking", () => {
  const raw = [
    "标题：P0导出拦截前端核对",
    "大题：解答题 | 解答题 | 8",
    "1. 如图，在 Rt△ABC 中，求 AB 的长。",
    "答案：10",
    "解析：略。",
    "试卷结束",
  ].join("\n");
  const parsed = parsePasteTextOffline(raw, { subject_id: "math" });
  const gate = collectSingleQuestionGateIssues(parsed.draft);
  assert.equal(gate.unreadyQuestionIds.length, 1);
  assert.equal(gate.issues[0].kind, "missing_diagram");
  assert.equal(gate.issues[0].severity, "P0");
});

test("Attempt 13: English grammar and Science core method card prompt refinements", () => {
  const eng = buildAuthoringBundle({
    subjectId: "english",
    grade: "八年级上",
    region: "浙江",
    requirement: "八年级上册期末英语综合卷（含语法填空）",
  });
  assert.match(eng.apiPrompt, /冠词、介词、连词、代词/);
  assert.match(eng.apiPrompt, /can \/ may/);

  const sci = buildAuthoringBundle({
    subjectId: "zj_science",
    grade: "八年级上",
    region: "浙江",
    requirement: "八年级上册科学期末综合卷",
  });
  assert.match(sci.apiPrompt, /纸板 F/);
  assert.match(sci.apiPrompt, /法线 ON/);
});
