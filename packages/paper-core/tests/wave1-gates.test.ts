import test from "node:test";
import assert from "node:assert/strict";
import { appendPaper } from "../src/importHints.ts";
import { parsePasteTextOffline } from "../src/parser.ts";
import { computeNumbering, projectDocumentForAudience } from "../src/index.ts";
import { snapshotToTypstSource } from "../src/typst.ts";
import { generateMobileDocx } from "../src/ooxml.ts";
import { externalPrompt, teachingBrief } from "../src/prompt.ts";
import { typedConditions } from "../src/paperDisplay.ts";
import { inflateRawSync } from "node:zlib";

function extractDocxDocumentXml(bytes: Uint8Array): string {
  // Stored ZIP entries: scan for "word/document.xml"
  const buf = Buffer.from(bytes);
  const name = Buffer.from("word/document.xml", "utf8");
  let offset = 0;
  while (offset + 30 < buf.length) {
    if (buf.readUInt32LE(offset) !== 0x04034b50) break;
    const method = buf.readUInt16LE(offset + 8);
    const compSize = buf.readUInt32LE(offset + 18);
    const nameLen = buf.readUInt16LE(offset + 26);
    const extraLen = buf.readUInt16LE(offset + 28);
    const entryName = buf.subarray(offset + 30, offset + 30 + nameLen).toString("utf8");
    const dataStart = offset + 30 + nameLen + extraLen;
    const rawData = buf.subarray(dataStart, dataStart + compSize);
    if (entryName === name.toString("utf8")) {
      return method === 0 ? rawData.toString("utf8") : inflateRawSync(rawData).toString("utf8");
    }
    offset = dataStart + compSize;
  }
  throw new Error("word/document.xml not found");
}

const BARE_LINE_RE = /^\s*\d+\s*[.．、]\s*(?:[（(\[]\s*\d+\s*[)）\]]\s*(?:_{2,}|＿{2,})?|_{2,}\s*\d*\s*_{0,}|\[\[\s*\d+\s*\]\])?\s*$/;

test("goal2a: 05 cloze and 12 grammar inline blanks skip trailing bare numbered lines in typst & ooxml", () => {
  const makeRaw = (typeName: string) => `标题：Midterm Review Practice
大题：Grammar in Context | ${typeName} | 1
说明：Fill in each blank.
材料：
Last Sunday we (1)____ (arrive) early and (2)____ (see) a robot.
材料结束
1. (1)
答案：arrived
解析：过去时。
2. (2)
答案：saw
解析：过去时。
组结束
大题：Reading | 阅读理解 | 2
材料：
Tom enjoys reading books every evening.
材料结束
3. What does Tom enjoy?
A. Reading
B. Swimming
C. Running
D. Singing
答案：A
解析：原文。
组结束`;

  for (const label of ["完形填空", "语法填空"]) {
    const doc = parsePasteTextOffline(makeRaw(label), { subject_id: "english" }).draft;
    doc.meta.grade = "八年级";
    doc.meta.minutes = 25;
    const snap = projectDocumentForAudience(doc, "student");

    const typ = snapshotToTypstSource(snap);
    const bareTyp = typ.split(/\r?\n/).filter((l) => BARE_LINE_RE.test(l));
    assert.deepEqual(bareTyp, [], `${label} typst had bare lines: ${bareTyp}`);
    assert.ok(typ.includes("3. What does Tom enjoy?"), `${label} typst lost Q3 numbering`);
    assert.ok(typ.includes("八年级") && typ.includes("英语") && typ.includes("25 分钟"), `${label} typst header missing meta`);

    const docx = generateMobileDocx(snap);
    const xml = extractDocxDocumentXml(docx);
    assert.ok(!/<w:t[^>]*>1\.\s*\(1\)<\/w:t>/.test(xml), `${label} ooxml leaked 1. (1)`);
    assert.ok(!/<w:t[^>]*>2\.\s*\(2\)<\/w:t>/.test(xml), `${label} ooxml leaked 2. (2)`);
    assert.ok(xml.includes("3. What does Tom enjoy?"), `${label} ooxml lost Q3 numbering`);
    assert.ok(xml.includes("八年级") && xml.includes("英语") && xml.includes("25 分钟"), `${label} ooxml header missing meta`);
  }
});

test("goal2b: appendPaper auto-merges matching sections (06 判断题) and supports explicit opt-out", () => {
  const base = parsePasteTextOffline(
    `标题：九年级社会阶段练习
大题：一、判断题 | 判断题 | 2
1. 1689年英国通过《权利法案》。
答案：正确
解析：史实。
大题：二、选择题 | 选择题 | 3
2. 下列事件发生在1789年的是？
A. 攻占巴士底狱
B. 光荣革命
答案：A
解析：史实。`,
    { subject_id: "zj_social" }
  ).draft;

  const incoming = parsePasteTextOffline(
    `标题：补题
大题：五、判断题 | 判断题 | 2
1. 瓦特改良了蒸汽机。
答案：
解析：补题缺答案。
大题：六、材料分析（二） | 简答题 | 6
2. 简述工业革命的影响。
答案：推动生产力发展。
解析：要点。`,
    { subject_id: "zj_social" }
  ).draft;

  const incomingQ1 = incoming.sections[0].groups[0].questions[0];
  const incomingIssue = {
    level: "error" as const,
    code: "missing_answer",
    entity_id: incomingQ1.id,
    group_id: incoming.sections[0].groups[0].id,
    question_no: 1,
    field: "answers",
    message: "第 1 题缺答案",
  };
  const baseQ2 = base.sections[1].groups[0].questions[0];
  const existingIssue = {
    level: "warning" as const,
    code: "score_check",
    entity_id: baseQ2.id,
    group_id: base.sections[1].groups[0].id,
    question_no: 2,
    field: "points_value",
    message: "第 2 题分值核对",
  };

  // Default: mergeMatchingSections = true
  const merged = appendPaper(base, incoming, [incomingIssue], {}, [existingIssue]);
  assert.equal(merged.mergedCount, 1);
  // Sections: 判断题 (merged 2 questions), 选择题 (1), 材料分析（二） (1) -> 3 sections, NOT 4!
  assert.equal(merged.doc.sections.length, 3);
  assert.equal(merged.doc.sections[0].groups.reduce((n, g) => n + g.questions.length, 0), 2);
  const num = computeNumbering(merged.doc);
  assert.equal(num.questionCount, 4);
  assert.equal(num.totalScore, 2 + 2 + 3 + 6);
  // Remapped issues track final continuous numbers: merged 判断题 becomes Q2, shifted 选择题 becomes Q3!
  assert.equal(merged.issues[0].question_no, 2);
  assert.equal(merged.issues[0].message, "第 2 题缺答案");
  assert.equal(merged.existingIssues[0].question_no, 3);
  assert.equal(merged.existingIssues[0].message, "第 3 题分值核对");

  // Explicit opt-out: mergeMatchingSections = false
  const separate = appendPaper(base, incoming, [incomingIssue], { mergeMatchingSections: false });
  assert.equal(separate.mergedCount, 0);
  assert.equal(separate.doc.sections.length, 4);
});

test("goal3 & goal4: prompt guidance and duration metadata extraction", () => {
  const mathPrompt = externalPrompt(teachingBrief("函数", ["学科：数学"]));
  assert.ok(mathPrompt.includes("定义域") && mathPrompt.includes("分散"));
  const zhPrompt = externalPrompt(teachingBrief("阅读", ["学科：语文"]));
  assert.ok(zhPrompt.includes("原文") && zhPrompt.includes("备选字"));

  assert.deepEqual(typedConditions("初二英语，限时40分钟"), { grade: "八年级", duration: "40分钟" });
  assert.deepEqual(typedConditions("30 分钟随堂小测"), { grade: "", duration: "30分钟" });

  const parsed = parsePasteTextOffline(
    `标题：六年级英语小测\n说明：限时15分钟完成。\n大题：选择题 | 选择题 | 2\n1. Hi\nA. a\nB. b\n答案：A\n解析：ok`,
    { subject_id: "english" }
  ).draft;
  assert.equal(parsed.meta.grade, "六年级");
  assert.equal(parsed.meta.minutes, 15);
});
