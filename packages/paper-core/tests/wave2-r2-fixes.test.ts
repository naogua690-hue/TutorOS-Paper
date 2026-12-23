import test from "node:test";
import assert from "node:assert/strict";
import { appendPaper, normalizeStemForDedup } from "../src/importHints.ts";
import { parsePasteTextOffline, stripRubricPrefix } from "../src/parser.ts";
import { computeNumbering, projectDocumentForAudience } from "../src/index.ts";
import { buildAiQuestionPrompt, externalPrompt, supplementContext, teachingBrief } from "../src/prompt.ts";
import { snapshotToTypstSource } from "../src/typst.ts";

test("P1-01: appendPaper merges synonymous true_false/choice/fill sections without shared passages", () => {
  const base = parsePasteTextOffline(
    `标题：九年级社会阶段练习
大题：一、判断题 | 判断题 | 2
1. 1689年英国通过《权利法案》。
答案：正确
解析：史实。
大题：二、选择题 | 选择题 | 3
2. 下列发明属于工业革命的是？
A. 蒸汽机
B. 造纸术
答案：A
解析：史实。
大题：三、填空题 | 填空题 | 2
3. 文艺复兴核心思想是____。
答案：人文主义
解析：史实。`,
    { subject_id: "zj_social" }
  ).draft;

  const incoming = parsePasteTextOffline(
    `标题：AI 补题
大题：四、判断正误 | 判断题 | 2
1. 瓦特改良了蒸汽机。
答案：正确
解析：史实。`,
    { subject_id: "zj_social" }
  ).draft;

  const merged = appendPaper(base, incoming, []);
  assert.equal(merged.mergedCount, 1);
  assert.equal(merged.doc.sections.length, 3);
  assert.equal(
    merged.doc.sections[0].groups.reduce((n, g) => n + g.questions.length, 0),
    2
  );
  const num = computeNumbering(merged.doc);
  assert.equal(num.questionCount, 4);
  assert.equal(num.totalScore, 2 + 2 + 3 + 2);

  // Also test 单选题 -> 选择题 and 填空 -> 填空题
  const incomingMore = parsePasteTextOffline(
    `标题：AI 补题二
大题：五、单选题 | 选择题 | 3
1. 启蒙运动中心在？
A. 法国
B. 德国
答案：A
解析：史实。
大题：六、填空 | 填空题 | 2
2. 新航路开辟后世界连为一个____。
答案：整体
解析：史实。`,
    { subject_id: "zj_social" }
  ).draft;

  const mergedMore = appendPaper(merged.doc, incomingMore, []);
  assert.equal(mergedMore.mergedCount, 2);
  assert.equal(mergedMore.doc.sections.length, 3);
  assert.equal(computeNumbering(mergedMore.doc).questionCount, 6);

  // Opt-out keeps separate
  const separated = appendPaper(base, incoming, [], { mergeMatchingSections: false });
  assert.equal(separated.mergedCount, 0);
  assert.equal(separated.doc.sections.length, 4);
});

test("P1-04: parser and typst strip repeated leading 评分： prefixes", () => {
  assert.equal(stripRubricPrefix("评分：评分：内容要点齐全（4分）"), "内容要点齐全（4分）");
  assert.equal(stripRubricPrefix("评分标准：语言准确"), "语言准确");

  const doc = parsePasteTextOffline(
    `标题：英语写作
大题：书面表达 | 书面表达 | 8
1. Write about your weekend.
答案：I read books.
解析：要点明确。
评分：评分：内容要点齐全（4分）；评分要点：语言准确（4分）`,
    { subject_id: "english" }
  ).draft;

  assert.deepEqual(doc.sections[0].groups[0].questions[0].rubric, [
    "内容要点齐全（4分）",
    "语言准确（4分）",
  ]);

  const snap = projectDocumentForAudience(doc, "teacher");
  const typ = snapshotToTypstSource(snap);
  assert.ok(!typ.includes("评分标准：评分："));
  assert.ok(typ.includes("评分标准：内容要点齐全（4分）；语言准确（4分）"));
});

test("R2-P1-01: zj_social ('社会 / 文综') matches social redlines and bar/line/pie diagram hint", () => {
  const prompt = buildAiQuestionPrompt({
    subjectId: "zj_social",
    grade: "九年级",
    topic: "近代民主进程",
    mode: "blueprint",
    sections: [{ sectionType: "short_answer", count: 2, scoreEach: 6 }],
  });
  assert.ok(prompt.includes("社会硬红线"), "zj_social prompt must include 社会硬红线");
  assert.ok(
    prompt.includes("bar/line/pie"),
    "zj_social prompt must include bar/line/pie diagram guidance"
  );

  // Also verify multi-line supplementContext triggers social redlines
  const socialDoc = parsePasteTextOffline(
    `标题：九年级社会阶段练习
大题：一、判断题 | 判断题 | 2
1. 1689年英国通过《权利法案》。
答案：正确
解析：史实。`,
    { subject_id: "zj_social" }
  ).draft;
  const supCtx = supplementContext(socialDoc);
  assert.ok(supCtx.includes("严禁重复或改写复述已有题干"));
  const supPrompt = externalPrompt(teachingBrief("再出2道材料题", [supCtx]));
  assert.ok(supPrompt.includes("社会硬红线"));
  assert.ok(supPrompt.includes("bar/line/pie"));
});

test("R2-P1-02: appendPaper deduplicates verbatim repeated stems and drops empty incoming sections", () => {
  assert.equal(
    normalizeStemForDedup("7. 1689年英国通过《权利法案》 （ ）"),
    normalizeStemForDedup("3. 1689年英国通过权利法案。")
  );
  // Math operators preserved so + and - never collide
  assert.notEqual(
    normalizeStemForDedup("1. 计算 $1 + 2 =$ ____"),
    normalizeStemForDedup("1. 计算 $1 - 2 =$ ____")
  );

  const base = parsePasteTextOffline(
    `标题：温州社会练习
大题：一、选择题 | 选择题 | 3
1. 下列发明属于工业革命的是？
A. 蒸汽机
B. 造纸术
答案：A
解析：史实。
2. 下列说法正确的是（　　）
A. 地球自西向东自转
B. 太阳绕地球公转
答案：A
解析：史实。
3. 1689年英国通过《权利法案》。
答案：正确
解析：史实。`,
    { subject_id: "zj_social" }
  ).draft;

  // Incoming has: 1 verbatim duplicate of Q3 (entire section should be dropped!),
  // 1 choice with same generic stem as Q2 but DIFFERENT options (must be kept!),
  // and 1 choice duplicating Q1 with reordered options (must be deduped!).
  const incoming = parsePasteTextOffline(
    `标题：AI 补题
大题：判断正误 | 判断题 | 2
1. 1689年，英国通过《权利法案》（ ）
答案：错误
解析：重复题应被去重。
大题：单选题 | 选择题 | 3
2. 下列发明属于工业革命的是？
A. 造纸术
B. 蒸汽机
答案：B
解析：选项相同但顺序不同，也应去重。
3. 下列说法正确的是（　　）
A. 文艺复兴源于意大利
B. 启蒙运动源于日本
答案：A
解析：同通用题干但选项不同，不应误删。`,
    { subject_id: "zj_social" }
  ).draft;

  const dupIssueQ1 = incoming.sections[0].groups[0].questions[0];
  const res = appendPaper(base, incoming, [
    {
      level: "error",
      code: "missing_answer",
      entity_id: dupIssueQ1.id,
      group_id: incoming.sections[0].groups[0].id,
      question_no: 1,
      field: "answers",
      message: "第 1 题缺答案",
    },
  ]);

  assert.equal(res.dedupedCount, 2);
  // Empty 判断正误 section must not be added; only base section 0 remains with Q1, Q2, Q3 + kept Q3'
  assert.equal(res.doc.sections.length, 1);
  assert.equal(computeNumbering(res.doc).questionCount, 4);
  // Dangling issue on dropped duplicate question must be filtered out
  assert.equal(res.issues.length, 0);
});
