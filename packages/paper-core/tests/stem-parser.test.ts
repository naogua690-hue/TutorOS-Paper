import test from "node:test";
import assert from "node:assert/strict";
import { parsePasteTextOffline } from "../src/parser.ts";
import { computeNumbering } from "../src/numbering.ts";
import { computeTaskTier } from "../src/authoring/tier.ts";
import { buildAuthoringBundle } from "../src/authoring/index.ts";

test("parsePasteTextOffline parses STEM subparts, multiline experiment steps, and non-uniform scores", () => {
  const raw = [
    "标题：八年级理科综合解析回归卷",
    "大题：实验探究题 | 简答题 | 10",
    "1. 某小组按以下两步探究浮力：",
    "步骤①：用弹簧测力计测得重力为 $5.4\\,\\text{N}$；",
    "步骤②：全部浸没在水中示数为 $3.4\\,\\text{N}$。",
    "请回答：",
    "(1) 铝块受到的浮力为多少？（4分）",
    "（2）写出实验结论。（6分）",
    "答案：(1) $2.0\\,\\text{N}$；(2) 排开液体体积越大浮力越大",
    "解析：由阿基米德原理计算。",
    "评分：(1) 算得2.0N（4分）；(2) 结论正确（6分）",
    "大题：解答题 | 解答题 | 9",
    "2. （本题6分）解方程 $2x - 4 = 0$。",
    "答案：$x = 2$",
    "3. （8分）已知等腰三角形。",
    "① 求高 $AD$ 的长；",
    "② 求面积。",
    "答案：① $8$；② $48$",
    "4. (10分) 一次函数利润最值问题。",
    "(1) 写出 $y$ 关于 $x$ 的函数解析式；",
    "(2) 求最大利润。",
    "答案：(1) $y = -2x + 240$；(2) $200$",
    "5. 【12分】压轴几何探究题。",
    "(1) 求证：$\\triangle ACF \\cong \\triangle CBE$；",
    "(2) 当 $CD = 3$ 时求 $CF$；",
    "(3) 探究线段 $AF, CF, EF$ 之间的数量关系。",
    "答案：(1) 见解析；(2) $12/5$；(3) $EF = CF$",
    "试卷结束",
    "提示：忽略试卷结束后的说明文字。",
  ].join("\n");

  const res = parsePasteTextOffline(raw, { subject_id: "math" });
  assert.equal(res.summary.unparsed_count, 0);
  assert.equal(res.summary.question_count, 5);
  assert.equal(res.summary.missing_answer_count, 0);

  const num = computeNumbering(res.draft);
  assert.equal(num.totalScore, 46);
  assert.deepEqual(
    num.questions.map((q) => q.score),
    [10, 6, 8, 10, 12],
  );

  const q1 = num.questions[0].question;
  assert.ok(q1.stem.includes("步骤①"));
  assert.ok(q1.stem.includes("请回答："));
  assert.equal(q1.subparts.length, 2);
  assert.deepEqual(
    q1.subparts.map((sp) => sp.points_value),
    [4, 6],
  );

  const q3 = num.questions[2].question;
  assert.equal(q3.subparts.length, 2);
  assert.equal(q3.points_value, 8);

  const q5 = num.questions[4].question;
  assert.equal(q5.points_value, 12);
  assert.equal(q5.subparts.length, 3);
  assert.ok(q5.subparts[0].stem.includes("\\triangle ACF"));
});

test("computeTaskTier apiHint points to in-page AI settings button instead of top-right menu", () => {
  const strongBundle = buildAuthoringBundle({
    subjectId: "math",
    grade: "八年级上",
    mode: "综合试卷",
    requirement: "温州八年级上册数学期末综合模拟卷，共24题，120分",
  });
  const strongTier = computeTaskTier(strongBundle.spec, strongBundle.summary);
  assert.equal(strongTier.tier, "strong_reasoning");
  assert.ok(!strongTier.apiHint.includes("右上角设置"));
  assert.ok(strongTier.apiHint.includes("打开 AI 设置"));

  const lightBundle = buildAuthoringBundle({
    subjectId: "math",
    grade: "七年级上",
    requirement: "有理数加减 5 道口算练习",
  });
  const lightTier = computeTaskTier(lightBundle.spec, lightBundle.summary);
  assert.equal(lightTier.tier, "light");
  assert.ok(!lightTier.apiHint.includes("右上角设置"));
  assert.ok(lightTier.apiHint.includes("打开 AI 设置"));
});
