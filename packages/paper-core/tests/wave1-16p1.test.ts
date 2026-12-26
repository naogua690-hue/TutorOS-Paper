import assert from "node:assert/strict";
import test from "node:test";
import { appendPaper, stemSimilarity, normalizeStemForDedup, NEAR_DUP_THRESHOLD } from "../src/importHints.ts";
import { projectDocumentForAudience } from "../src/filter.ts";
import { buildAiQuestionPrompt } from "../src/prompt.ts";
import { parsePasteTextOffline } from "../src/parser.ts";

test("Module C: stemSimilarity and appendPaper filter near-duplicate questions (>= 0.65)", () => {
  const a = normalizeStemForDedup("1. 温州民营经济是地方经济的重要支柱产业。");
  const b = normalizeStemForDedup("2. 温州民营经济是地方经济的重要支柱。");
  const c = normalizeStemForDedup("3. 下列哪项属于古代海上丝绸之路港口？");
  assert.ok(stemSimilarity(a, b) >= NEAR_DUP_THRESHOLD, `expected >= 0.65, got ${stemSimilarity(a, b)}`);
  assert.ok(stemSimilarity(a, c) < NEAR_DUP_THRESHOLD);

  const baseRaw = [
    "标题：社会测试卷",
    "大题：一、判断题 | 判断题 | 2",
    "1. 温州民营经济是地方经济的重要支柱产业。",
    "答案：正确",
    "解析：基础表述。",
  ].join("\n");
  const incRaw = [
    "标题：补题",
    "大题：判断题 | 判断题 | 2",
    "1. 温州民营经济是地方经济的重要支柱。",
    "答案：正确",
    "解析：与原题近义。",
    "2. 温州位于浙江省东南部沿海地区，历史文化底蕴深厚。",
    "答案：正确",
    "解析：新题1。",
    "3. 温州位于浙江省东南部沿海地区，历史文化底蕴非常深厚。",
    "答案：正确",
    "解析：与同批前序题近义。",
    "4. 明清时期海上贸易受到海禁政策影响。",
    "答案：正确",
    "解析：新题2。",
    "5. 改革开放极大解放和发展了社会生产力。",
    "答案：正确",
    "解析：超出 maxCount=1 时应被截断。",
  ].join("\n");

  const base = parsePasteTextOffline(baseRaw, { subject_id: "zj_social" }).draft;
  const incoming = parsePasteTextOffline(incRaw, { subject_id: "zj_social" }).draft;

  const res = appendPaper(base, incoming, [], { maxCount: 1 });
  assert.equal(res.dedupedCount, 2);
  assert.equal(res.nearDedupedCount, 2);
  assert.equal(res.truncatedCount, 2);
  assert.match(res.dedupNote, /近义/);
  assert.match(res.dedupNote, /截断 2 题/);

  const finalQuestions = res.doc.sections.flatMap((s) => s.groups.flatMap((g) => g.questions));
  assert.equal(finalQuestions.length, 2); // 1 base + 1 kept incoming
});

test("Module B: projectDocumentForAudience splits student/teacher diagram images", () => {
  const doc = parsePasteTextOffline(
    [
      "标题：物理受力分析",
      "大题：一、解答题 | 解答题 | 8",
      "1. 木块静止在斜面上，请画出受力示意图。",
      "答案：受 G、N、f 三个力。",
      "解析：平衡条件。",
    ].join("\n"),
    { subject_id: "physics" }
  ).draft;
  const q = doc.sections[0].groups[0].questions[0];
  q.media = [
    { type: "image", asset_id: "1".repeat(64), alt: "【学生题图】斜面木块受力" },
    { type: "image", asset_id: "2".repeat(64), alt: "【教师解析图】斜面木块受力" },
    { type: "image", asset_id: "3".repeat(64), alt: "共用示意图" },
  ];

  const student = projectDocumentForAudience(doc, "student");
  const teacher = projectDocumentForAudience(doc, "teacher");
  const sImgs = student.sections[0].groups[0].questions[0].media.filter((m) => m.type === "image");
  const tImgs = teacher.sections[0].groups[0].questions[0].media.filter((m) => m.type === "image");
  assert.deepEqual(
    sImgs.map((m) => m.asset_id),
    ["1".repeat(64), "3".repeat(64)]
  );
  assert.deepEqual(
    tImgs.map((m) => m.asset_id),
    ["2".repeat(64), "3".repeat(64)]
  );
  assert.equal(sImgs[0].alt, "斜面木块受力");
  assert.equal(tImgs[0].alt, "斜面木块受力");
});

test("Module D: prompt redlines include subject establishment and workload guidance", () => {
  const zh = buildAiQuestionPrompt({ subjectId: "chinese", mode: "free", extraRequirements: "语文综合练" });
  assert.match(zh, /踢足球和打篮球/);
  assert.match(zh, /多次写到/);
  assert.match(zh, /正反合理表态/);
  assert.match(zh, /教师指定联读写作时保留关联/);
  assert.match(zh, /按学段、阅读量和步骤合理估时/);
  assert.doesNotMatch(zh, /作文禁再写|60–70 分钟/);

  const en = buildAiQuestionPrompt({ subjectId: "english", mode: "free", extraRequirements: "八年级英语" });
  assert.match(en, /had \+ done/);
  assert.match(en, /would \+ do/);
  assert.match(en, /will go \/ are going to go/);
  assert.match(en, /全部评分硬要求/);
  assert.match(en, /单引号/);

  const ph = buildAiQuestionPrompt({ subjectId: "physics", mode: "free", extraRequirements: "连接体受力" });
  assert.match(ph, /轻绳只能承受拉力不能推物块/);
  assert.match(ph, /forces 数组/);
  assert.match(ph, /N=90°\+θ/);

  const so = buildAiQuestionPrompt({ subjectId: "zj_social", mode: "free", extraRequirements: "社会材料" });
  assert.match(so, /模拟数据/);
  assert.match(so, /最多只出现 1 道题/);
  assert.doesNotMatch(so, /市舶/);

  const ma = buildAiQuestionPrompt({ subjectId: "math", mode: "free", extraRequirements: "函数大题" });
  assert.match(ma, /分步\/小问采分点拆分/);
  assert.match(ma, /未写“如图”/);
});
