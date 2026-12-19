import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  addOption,
  addQuestion,
  addSection,
  addSubpart,
  assignUnparsedBlockToGroup,
  buildAiQuestionPrompt,
  buildPaperBundle,
  buildTypstPackage,
  canRedo,
  canUndo,
  collectReferencedAssetIds,
  computeNumbering,
  createEmptyDraft,
  createHistory,
  deleteQuestion,
  formatSectionHeading,
  generateMobileDocx,
  latexToOmmlBody,
  moveQuestion,
  moveSection,
  parsePaperBundle,
  parsePasteTextOffline,
  parseZip,
  projectDocumentForAudience,
  pushHistory,
  redoHistory,
  resolvePassageBlanks,
  snapshotToTypstSource,
  stripLeadingSectionNumeral,
  undoHistory,
  updateQuestion,
} from "../src/index.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SRC_DIR = path.resolve(__dirname, "../src");
const SAMPLES_DIR = path.resolve(__dirname, "../../../samples");

test("paper-core src has zero DOM, Node, or platform-specific imports", () => {
  const forbidden = /\b(window\.|document\.(?!ts\b)|localStorage|navigator\.|process\.|node:|require\(|from\s+["']react|@capacitor|android)/;
  for (const file of fs.readdirSync(SRC_DIR)) {
    if (!file.endsWith(".ts")) continue;
    const text = fs.readFileSync(path.join(SRC_DIR, file), "utf-8");
    const nonComment = text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
    assert.doesNotMatch(nonComment, forbidden, `Forbidden platform reference in ${file}`);
  }
});

test("stripLeadingSectionNumeral and formatSectionHeading prevent duplicate numerals", () => {
  assert.equal(stripLeadingSectionNumeral("一、选择题"), "选择题");
  assert.equal(stripLeadingSectionNumeral("二. 解答题"), "解答题");
  assert.equal(stripLeadingSectionNumeral("Reading Comprehension"), "Reading Comprehension");
  assert.equal(formatSectionHeading(0, "一、选择题"), "一、选择题");
  assert.equal(formatSectionHeading(1, "解答题"), "二、解答题");
});

test("resolvePassageBlanks handles both 1-based and already-global blanks", () => {
  const globalBody = "First, write (5)____ carefully. Second, (6)____ your notes.";
  assert.equal(
    resolvePassageBlanks(globalBody, "word_bank", 5, 2),
    "First, write (5) __________ carefully. Second, (6) __________ your notes."
  );

  const oneBasedBody = "First, write (1)____ carefully. Second, (2)____ your notes.";
  assert.equal(
    resolvePassageBlanks(oneBasedBody, "word_bank", 5, 2),
    "First, write (5) __________ carefully. Second, (6) __________ your notes."
  );

  const clozeBody = "He went ___1___ school and met ___2___ friends.";
  assert.equal(
    resolvePassageBlanks(clozeBody, "cloze", 11, 2),
    "He went ___11___ school and met ___12___ friends."
  );
});

test("immutable edit commands, numbering, and undo/redo history work end-to-end", () => {
  let doc = createEmptyDraft("math", "单元测试卷");
  let hist = createHistory(doc);

  doc = addSection(doc, { title: "选择题", section_type: "choice", score_each: 4 });
  hist = pushHistory(hist, doc);

  const sec1 = doc.sections[0];
  const grp1 = sec1.groups[0];
  const q1 = grp1.questions[0];

  doc = updateQuestion(doc, sec1.id, grp1.id, q1.id, {
    stem: "1 + 1 = ?",
    answers: ["A"],
    explanation: "基础加法",
  });
  doc = addQuestion(doc, sec1.id, grp1.id, {
    stem: "2 + 2 = ?",
    answers: ["B"],
    points_value: 6,
  });
  doc = addOption(doc, sec1.id, grp1.id, q1.id, "额外选项E");
  doc = addSubpart(doc, sec1.id, grp1.id, q1.id, { stem: "补充说明", answers: ["略"] });
  hist = pushHistory(hist, doc);

  const summary = computeNumbering(doc);
  assert.equal(summary.questionCount, 2);
  assert.equal(summary.totalScore, 10);
  assert.equal(summary.sections[0].displayHeading, "一、选择题");
  assert.equal(doc.sections[0].groups[0].questions[0].options.length, 5);

  const q2Id = doc.sections[0].groups[0].questions[1].id;
  doc = moveQuestion(doc, sec1.id, grp1.id, q2Id, -1);
  assert.equal(doc.sections[0].groups[0].questions[0].id, q2Id);

  doc = addSection(doc, { title: "解答题", section_type: "solution", score_each: 10 });
  doc = moveSection(doc, doc.sections[1].id, -1);
  assert.equal(doc.sections[0].title, "解答题");

  doc = deleteQuestion(doc, sec1.id, grp1.id, q2Id);
  assert.equal(computeNumbering(doc).questionCount, 2);

  assert.equal(canUndo(hist), true);
  assert.equal(canRedo(hist), false);
  const undone = undoHistory(hist);
  assert.equal(computeNumbering(undone.present).questionCount, 1);
  assert.equal(canRedo(undone), true);
  const redone = redoHistory(undone);
  assert.equal(computeNumbering(redone.present).questionCount, 2);
});

test("projectDocumentForAudience strictly prevents student leakage on real samples", () => {
  for (const sampleName of ["english_sample.json", "math_sample.json"]) {
    const doc = JSON.parse(fs.readFileSync(path.join(SAMPLES_DIR, sampleName), "utf-8"));
    const student = projectDocumentForAudience(doc, "student");
    const teacher = projectDocumentForAudience(doc, "teacher");
    const quick = projectDocumentForAudience(doc, "teacher_quick");

    const studentJson = JSON.stringify(student);
    assert.ok(!studentJson.includes('"answers"'), `${sampleName}: student leaked answers`);
    assert.ok(!studentJson.includes('"explanation"'), `${sampleName}: student leaked explanation`);
    assert.ok(!studentJson.includes('"rubric"'), `${sampleName}: student leaked rubric`);

    assert.equal(student.question_count, teacher.question_count);
    assert.equal(student.total_score, teacher.total_score);

    const teacherJson = JSON.stringify(teacher);
    assert.ok(teacherJson.includes('"answers"'));
    assert.ok(teacherJson.includes('"explanation"'));

    const quickJson = JSON.stringify(quick);
    assert.ok(quickJson.includes('"answers"'));
    assert.ok(!quickJson.includes('"explanation"'));
  }

  // Verify english_sample word_bank blanks are (5) and (6), NOT (9) and (10)
  const eng = JSON.parse(fs.readFileSync(path.join(SAMPLES_DIR, "english_sample.json"), "utf-8"));
  const studentEng = projectDocumentForAudience(eng, "student");
  const wbSec = studentEng.sections.find((s) => s.section_type === "word_bank");
  assert.ok(wbSec);
  const body = wbSec.groups[0].passage_body;
  assert.match(body, /\(5\) __________/);
  assert.match(body, /\(6\) __________/);
  assert.doesNotMatch(body, /\(9\)/);
});

test("assignUnparsedBlockToGroup moves block cleanly and buildAiQuestionPrompt produces valid template", () => {
  let doc = createEmptyDraft("english", "AI 回填测试");
  doc = addSection(doc, { title: "阅读理解", section_type: "reading", score_each: 2 });
  doc = {
    ...doc,
    unparsed_blocks: [
      {
        span: { source_id: "src_1", start: 0, end: 12 },
        raw: "待归类题干文本",
        after_id: null,
        reason: "missing_number",
      },
    ],
  };
  doc = assignUnparsedBlockToGroup(doc, 0, doc.sections[0].id, doc.sections[0].groups[0].id);
  assert.equal(doc.unparsed_blocks.length, 0);
  assert.equal(doc.sections[0].groups[0].questions.length, 2);

  const prompt = buildAiQuestionPrompt({
    subjectId: "math",
    grade: "九年级",
    topic: "二次函数",
    sectionType: "choice",
    questionCount: 4,
    difficulty: "中等",
  });
  assert.match(prompt, /标题：九年级数学二次函数练习卷/);
  assert.match(prompt, /大题：选择题 \| 选择题 \| 3（共 4 题）/);
  assert.match(prompt, /共输出 4 题/);
  assert.doesNotMatch(prompt, /（主题干/);
  assert.match(prompt, /\n\n【四、严格输出协议】/);

  const wbPrompt = buildAiQuestionPrompt({
    mode: "single",
    subjectId: "english",
    grade: "八年级",
    topic: "校园环保",
    sectionType: "word_bank",
    questionCount: 5,
    extraRequirements: "贴近浙江中考风格",
  });
  assert.match(wbPrompt, /材料：/);
  assert.match(wbPrompt, /备选词：/);
  assert.match(wbPrompt, /材料结束/);
  assert.match(wbPrompt, /组结束/);
  assert.match(wbPrompt, /贴近浙江中考风格/);
  assert.doesNotMatch(wbPrompt, /arrive at the station/);

  const bpPrompt = buildAiQuestionPrompt({
    mode: "blueprint",
    subjectId: "math",
    topic: "一元二次方程",
    sections: [
      { sectionType: "choice", count: 4, scoreEach: 4 },
      { sectionType: "solution", count: 2, scoreEach: 10 },
    ],
  });
  assert.match(bpPrompt, /共 6 题/);
  assert.match(bpPrompt, /大题：选择题 \| 选择题 \| 4（共 4 题）/);
  assert.match(bpPrompt, /大题：解答题 \| 解答题 \| 10（共 2 题）/);
  assert.doesNotMatch(bpPrompt, /（主题干/);

  const adaptPrompt = buildAiQuestionPrompt({
    mode: "adapt",
    subjectId: "math",
    topic: "二次函数最值",
    sectionType: "solution",
    questionCount: 2,
    referenceMaterial: "已知抛物线 y = x^2 - 2x - 3，求顶点坐标。",
  });
  assert.match(adaptPrompt, /严禁照抄原题数值或原句/);
  assert.match(adaptPrompt, /【参考原题 \/ 素材】/);
  assert.match(adaptPrompt, /y = x\^2 - 2x - 3/);
});

test("generateMobileDocx produces valid OOXML with OMML, table, PNG image, and zero student leakage", async () => {
  let doc = createEmptyDraft("math", "OOXML 导出单测卷");
  doc = addSection(doc, { title: "解答题", section_type: "calculation", score_each: 10 });
  const sec = doc.sections[0];
  const grp = sec.groups[0];
  const q = grp.questions[0];
  const fakePng = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00]);
  const assetId = "a".repeat(64);

  doc = updateQuestion(doc, sec.id, grp.id, q.id, {
    stem: "计算 $\\frac{x+1}{2} + \\sqrt{y}$ 的值",
    answers: ["SECRET_ANS_MAIN"],
    explanation: "SECRET_EXPLANATION_TEXT",
    media: [
      { type: "table", rows: [["x", "1"], ["y", "4"]] },
      { type: "image", asset_id: assetId, alt: "示意图", width_mm: 80 },
    ],
  });
  doc = addSubpart(doc, sec.id, grp.id, q.id, {
    stem: "求 $x^2$ 的值",
    answers: ["SECRET_SUBPART_ANS"],
  });

  const omml = latexToOmmlBody("\\frac{a}{b} + \\sqrt{c}");
  assert.match(omml, /<m:f>/);
  assert.match(omml, /<m:rad>/);

  const studentSnap = projectDocumentForAudience(doc, "student");
  const studentDocx = generateMobileDocx(studentSnap, { [assetId]: fakePng });
  const entries = await parseZip(studentDocx);
  assert.ok(entries["[Content_Types].xml"]);
  const ctXml = new TextDecoder().decode(entries["[Content_Types].xml"]);
  assert.match(ctXml, /Extension="rels" ContentType="application\/vnd\.openxmlformats-package\.relationships\+xml"/);
  assert.ok(entries["word/document.xml"]);
  assert.ok(entries["word/media/image1.png"]);

  const docXml = new TextDecoder().decode(entries["word/document.xml"]);
  assert.match(docXml, /<m:oMath>/);
  assert.match(docXml, /<m:f>/);
  assert.match(docXml, /<m:rad>/);
  assert.match(docXml, /<w:tbl>/);
  assert.match(docXml, /<w:drawing>/);
  assert.doesNotMatch(docXml, /SECRET_ANS_MAIN/);
  assert.doesNotMatch(docXml, /SECRET_SUBPART_ANS/);
  assert.doesNotMatch(docXml, /SECRET_EXPLANATION_TEXT/);
});

test("buildPaperBundle and parsePaperBundle roundtrip with assets and reject corrupted bundles", async () => {
  let doc = createEmptyDraft("math", "离线包往返测试");
  doc = addSection(doc, { title: "选择题", section_type: "choice", score_each: 5 });
  const sec = doc.sections[0];
  const grp = sec.groups[0];
  const q = grp.questions[0];
  const assetId = "b".repeat(64);
  const pngBytes = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]);

  doc = updateQuestion(doc, sec.id, grp.id, q.id, {
    stem: "看图选答案",
    media: [{ type: "image", asset_id: assetId, alt: "图1", width_mm: 60 }],
  });

  const bundleBytes = buildPaperBundle(doc, { [assetId]: { bytes: pngBytes, ext: "png" } });
  const parsed = await parsePaperBundle(bundleBytes);
  assert.equal(parsed.manifest.format, "tutoros-paper-bundle");
  assert.equal(parsed.manifest.version, 1);
  assert.equal(parsed.manifest.paper_id, doc.meta.id);
  assert.deepEqual(parsed.manifest.asset_ids, [assetId]);
  assert.equal(parsed.document.meta.title, "离线包往返测试");
  assert.deepEqual(parsed.assets[assetId].bytes, pngBytes);

  await assert.rejects(
    () => parsePaperBundle(new Uint8Array([1, 2, 3, 4])),
    /无效的 ZIP 文件/
  );
});

test("parsePasteTextOffline parses english/math protocols and captures unparsed blocks", () => {
  const sample = [
    "标题：期中综合测试",
    "大题：阅读理解 | reading | 2",
    "说明：阅读短文，选择最佳答案。",
    "材料：",
    "Tom went to school early.",
    "材料结束",
    "1. Where did Tom go?",
    "A. School",
    "B. Park",
    "答案：A",
    "解析：文中明确提到 went to school。",
    "大题：解答题 | solution | 10",
    "2. 在 $\\triangle ABC$ 中，求证 $AB=AC$。",
    "分值：10",
    "答案：证明略 | 关键步骤",
    "游离无效行",
  ].join("\n");

  const res = parsePasteTextOffline(sample, { subject_id: "english" });
  assert.equal(res.draft.meta.title, "期中综合测试");
  assert.equal(res.draft.sections.length, 2);
  assert.equal(res.summary.question_count, 2);
  assert.equal(res.summary.unparsed_count, 1);
  assert.equal(res.draft.unparsed_blocks[0]?.raw, "游离无效行");
  assert.deepEqual(res.draft.sections[1]?.groups[0]?.questions[0]?.answers, ["证明略", "关键步骤"]);
});

test("snapshotToTypstSource enforces zero-leak for student and quotes multi-letter geometry points", () => {
  let doc = createEmptyDraft("math", "几何与选词测试");
  doc = addSection(doc, { title: "选择题", section_type: "choice", score_each: 3 });
  const sec = doc.sections[0];
  doc = addQuestion(doc, sec.id, undefined, "choice");
  const grp = doc.sections[0].groups[0];
  const q = grp.questions[0];
  doc = updateQuestion(doc, sec.id, grp.id, q.id, {
    stem: "在 $\\triangle ABC$ 中，已知 $AB = 3$。",
    options: [
      { key: "A", text: "3" },
      { key: "B", text: "4" },
    ],
    answers: ["A"],
    explanation: "绝密解析",
  });

  const studentSnap = projectDocumentForAudience(doc, "student");
  const studentTyp = snapshotToTypstSource(studentSnap);
  assert.match(studentTyp, /triangle\.t "ABC"/);
  assert.match(studentTyp, /"AB" = 3/);
  assert.doesNotMatch(studentTyp, /绝密解析/);
  assert.doesNotMatch(studentTyp, /答案：A/);

  const teacherSnap = projectDocumentForAudience(doc, "teacher");
  const teacherTyp = snapshotToTypstSource(teacherSnap);
  assert.match(teacherTyp, /答案：A/);
  assert.match(teacherTyp, /解析：绝密解析/);
});

test("snapshotToTypstSource renders 2x2 option grid, grade metadata, and student answer lines", () => {
  let doc = createEmptyDraft("math", "排版增强单测卷");
  doc = {
    ...doc,
    meta: { ...doc.meta, grade: "九年级" },
  };
  doc = addSection(doc, { title: "选择题", section_type: "choice", score_each: 3 });
  const cSec = doc.sections[0];
  doc = updateQuestion(doc, cSec.id, cSec.groups[0].id, cSec.groups[0].questions[0].id, {
    stem: "选出正确答案",
    options: [
      { key: "A", text: "1" },
      { key: "B", text: "2" },
      { key: "C", text: "3" },
      { key: "D", text: "4" },
    ],
    answers: ["A"],
  });

  doc = addSection(doc, { title: "解答题", section_type: "solution", score_each: 10 });
  const sSec = doc.sections[1];
  doc = updateQuestion(doc, sSec.id, sSec.groups[0].id, sSec.groups[0].questions[0].id, {
    stem: "证明三角形全等。",
    answers: ["略"],
  });
  doc = addQuestion(doc, sSec.id, sSec.groups[0].id, {
    stem: "不绘制留白线的解答题。",
    answer_lines: 0,
    answers: ["略"],
  });

  doc = addSection(doc, { title: "写作题", section_type: "writing", score_each: 15 });
  const wSec = doc.sections[2];
  doc = updateQuestion(doc, wSec.id, wSec.groups[0].id, wSec.groups[0].questions[0].id, {
    stem: "Write a short passage.",
    answers: ["Sample essay"],
  });

  const studentTyp = snapshotToTypstSource(projectDocumentForAudience(doc, "student"));
  assert.match(studentTyp, /年级：九年级/);
  assert.match(studentTyp, /#grid\(columns: \(1fr, 1fr, 1fr, 1fr\),/);
  assert.match(studentTyp, /第 #counter\(page\)\.display\(\) 页 \/ 共 #counter\(page\)\.final\(\)\.first\(\) 页/);
  const studentLineCount = (studentTyp.match(/#line\(length: 100%, stroke: 0\.4pt \+ gray\)/g) ?? []).length;
  // solution default 4 + explicit 0 + writing default 8 = 12
  assert.equal(studentLineCount, 12);

  const teacherTyp = snapshotToTypstSource(projectDocumentForAudience(doc, "teacher"));
  assert.match(teacherTyp, /年级：九年级/);
  const teacherLineCount = (teacherTyp.match(/#line\(length: 100%, stroke: 0\.4pt \+ gray\)/g) ?? []).length;
  assert.equal(teacherLineCount, 0);
});

test("generateMobileDocx embeds PNG/JPEG/WEBP with correct content types, aspect ratio, and subpart media", async () => {
  // Minimal PNG with 400x200 IHDR
  const pngBytes = new Uint8Array([
    0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
    0x00, 0x00, 0x00, 0x0d,
    0x49, 0x48, 0x44, 0x52, // IHDR
    0x00, 0x00, 0x01, 0x90, // width 400
    0x00, 0x00, 0x00, 0xc8, // height 200
    0x08, 0x02, 0x00, 0x00, 0x00,
  ]);
  // Minimal JPEG with SOF0 300x200 (3:2 ratio -> 80x53.3mm)
  const jpgBytes = new Uint8Array([
    0xff, 0xd8, // SOI
    0xff, 0xc0, // SOF0
    0x00, 0x11, // length 17
    0x08,       // precision
    0x00, 0xc8, // height 200
    0x01, 0x2c, // width 300
    0x03, 0x01, 0x11, 0x00, 0x02, 0x11, 0x00, 0x03, 0x11, 0x00,
    0xff, 0xd9, // EOI
  ]);
  // Minimal WEBP VP8X 200x400 (tall 1:2 ratio -> height capped at 110mm => 55x110mm)
  const webpBytes = new Uint8Array([
    0x52, 0x49, 0x46, 0x46, // RIFF
    0x1a, 0x00, 0x00, 0x00,
    0x57, 0x45, 0x42, 0x50, // WEBP
    0x56, 0x50, 0x38, 0x58, // VP8X
    0x0a, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00,
    0xc7, 0x00, 0x00,       // width - 1 = 199 => 200
    0x8f, 0x01, 0x00,       // height - 1 = 399 => 400
  ]);

  const grpAssetId = "1".repeat(64);
  const qAssetId = "2".repeat(64);
  const spAssetId = "3".repeat(64);

  let doc = createEmptyDraft("math", "多格式图片单测");
  doc = addSection(doc, { title: "解答题", section_type: "solution", score_each: 10 });
  const sec = doc.sections[0];
  const grp = sec.groups[0];
  const q = grp.questions[0];

  doc = {
    ...doc,
    sections: [
      {
        ...sec,
        groups: [
          {
            ...grp,
            media: [{ type: "image", asset_id: grpAssetId, alt: "材料图PNG", width_mm: 80 }],
            questions: [
              {
                ...q,
                stem: "多图测试题",
                media: [{ type: "image", asset_id: qAssetId, alt: "题图JPG", width_mm: 60 }],
                subparts: [
                  {
                    id: "sp_1",
                    stem: "第一小问",
                    answers: ["略"],
                    media: [{ type: "image", asset_id: spAssetId, alt: "小问图WEBP", width_mm: 50 }],
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
  };

  const snap = projectDocumentForAudience(doc, "student");
  const docxBytes = generateMobileDocx(snap, {
    [grpAssetId]: pngBytes,
    [qAssetId]: jpgBytes,
    [spAssetId]: webpBytes,
  });
  const entries = await parseZip(docxBytes);
  assert.ok(entries["word/media/image1.png"]);
  assert.ok(entries["word/media/image2.jpg"]);
  assert.ok(entries["word/media/image3.webp"]);

  const ctXml = new TextDecoder().decode(entries["[Content_Types].xml"]);
  assert.match(ctXml, /Extension="png" ContentType="image\/png"/);
  assert.match(ctXml, /Extension="jpg" ContentType="image\/jpeg"/);
  assert.match(ctXml, /Extension="webp" ContentType="image\/webp"/);

  const relsXml = new TextDecoder().decode(entries["word/_rels/document.xml.rels"]);
  assert.match(relsXml, /Target="media\/image1\.png"/);
  assert.match(relsXml, /Target="media\/image2\.jpg"/);
  assert.match(relsXml, /Target="media\/image3\.webp"/);

  const docXml = new TextDecoder().decode(entries["word/document.xml"]);
  // PNG 400x200 => 80mm x 40mm => cx=2880000, cy=1440000
  assert.match(docXml, /cx="2880000" cy="1440000"/);
  // JPEG 300x200 => 80mm x 53.3mm => cx=2880000, cy=1918800
  assert.match(docXml, /cx="2880000" cy="1918800"/);
  // WEBP 200x400 => height capped at 110mm => 55mm x 110mm => cx=1980000, cy=3960000
  assert.match(docXml, /cx="1980000" cy="3960000"/);
});

test("collectReferencedAssetIds and bundle roundtrip include group, question, and subpart media", async () => {
  const grpAssetId = "c".repeat(64);
  const qAssetId = "d".repeat(64);
  const spAssetId = "e".repeat(64);
  const sampleBytes = new Uint8Array([0xff, 0xd8, 0xff, 0x00]);

  let doc = createEmptyDraft("math", "子问图片收集测试");
  doc = addSection(doc, { title: "解答题", section_type: "solution", score_each: 10 });
  const sec = doc.sections[0];
  const grp = sec.groups[0];
  const q = grp.questions[0];

  doc = {
    ...doc,
    sections: [
      {
        ...sec,
        groups: [
          {
            ...grp,
            media: [{ type: "image", asset_id: grpAssetId, alt: "材料图" }],
            questions: [
              {
                ...q,
                stem: "主干",
                media: [{ type: "image", asset_id: qAssetId, alt: "题图" }],
                subparts: [
                  {
                    id: "sp_media",
                    stem: "小问",
                    answers: ["42"],
                    media: [{ type: "image", asset_id: spAssetId, alt: "小问图" }],
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
  };

  const ids = collectReferencedAssetIds(doc);
  assert.deepEqual(ids.sort(), [grpAssetId, qAssetId, spAssetId].sort());

  const bundleBytes = buildPaperBundle(doc, {
    [grpAssetId]: { bytes: sampleBytes, ext: "jpg" },
    [qAssetId]: { bytes: sampleBytes, ext: "jpg" },
    [spAssetId]: { bytes: sampleBytes, ext: "jpg" },
  });
  const parsed = await parsePaperBundle(bundleBytes);
  assert.equal(parsed.manifest.asset_ids.length, 3);
  assert.ok(parsed.assets[spAssetId]);
  assert.equal(parsed.assets[spAssetId].ext, "jpg");
});

test("snapshotToTypstSource maps image asset paths when provided", () => {
  const grpAssetId = "4".repeat(64);
  const qAssetId = "5".repeat(64);
  let doc = createEmptyDraft("math", "Typst 图片映射测试");
  doc = addSection(doc, { title: "选择题", section_type: "choice", score_each: 3 });
  const sec = doc.sections[0];
  const grp = sec.groups[0];
  const q = grp.questions[0];
  doc = {
    ...doc,
    sections: [
      {
        ...sec,
        groups: [
          {
            ...grp,
            media: [{ type: "image", asset_id: grpAssetId, alt: "材料图" }],
            questions: [
              {
                ...q,
                stem: "看图解题",
                media: [{ type: "image", asset_id: qAssetId, alt: "题图" }],
              },
            ],
          },
        ],
      },
    ],
  };

  const snap = projectDocumentForAudience(doc, "student");
  const typ = snapshotToTypstSource(snap, {
    [grpAssetId]: `assets/${grpAssetId}.png`,
    [qAssetId]: `assets/${qAssetId}.jpg`,
  });
  assert.match(typ, new RegExp(`#image\\("assets/${grpAssetId}\\.png"`));
  assert.match(typ, new RegExp(`#image\\("assets/${qAssetId}\\.jpg"`));
});

test("buildTypstPackage outputs self-contained .typ.zip with images and plain .typ without images", async () => {
  const grpAssetId = "6".repeat(64);
  const qAssetId = "7".repeat(64);
  const spAssetId = "8".repeat(64);
  const missingAssetId = "9".repeat(64);
  const pngBytes = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x11, 0x22]);
  const jpgBytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0x33, 0x44, 0x55]);

  // Case 1: no images -> plain .typ
  let plainDoc = createEmptyDraft("math", "无图试卷");
  plainDoc = addSection(plainDoc, { title: "选择题", section_type: "choice", score_each: 3 });
  const plainSnap = projectDocumentForAudience(plainDoc, "student");
  const plainPkg = buildTypstPackage(plainSnap, "无图试卷-student.typ");
  assert.equal(plainPkg.isZip, false);
  assert.equal(plainPkg.filename, "无图试卷-student.typ");
  assert.equal(plainPkg.mimeType, "text/plain;charset=utf-8");
  assert.equal(plainPkg.assetCount, 0);
  assert.deepEqual(plainPkg.missingAssetIds, []);
  assert.equal(new TextDecoder().decode(plainPkg.bytes), plainPkg.typSource);

  // Case 2: cached images + 1 missing image -> self-contained .typ.zip
  let imgDoc = createEmptyDraft("math", "含图试卷");
  imgDoc = addSection(imgDoc, { title: "解答题", section_type: "solution", score_each: 10 });
  const sec = imgDoc.sections[0];
  const grp = sec.groups[0];
  const q = grp.questions[0];
  imgDoc = {
    ...imgDoc,
    sections: [
      {
        ...sec,
        groups: [
          {
            ...grp,
            media: [{ type: "image", asset_id: grpAssetId, alt: "材料图" }],
            questions: [
              {
                ...q,
                stem: "结合图形作答",
                media: [
                  { type: "image", asset_id: qAssetId, alt: "题图" },
                  { type: "image", asset_id: missingAssetId, alt: "缺图" },
                ],
                subparts: [
                  {
                    id: "sp_1",
                    stem: "小问一",
                    answers: ["略"],
                    media: [{ type: "image", asset_id: spAssetId, alt: "小问图" }],
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
  };

  const imgSnap = projectDocumentForAudience(imgDoc, "student");
  const zipPkg = buildTypstPackage(imgSnap, "含图试卷-student.typ", {
    [grpAssetId]: { bytes: pngBytes, ext: "png" },
    [qAssetId]: { bytes: jpgBytes, ext: "jpg" },
    [spAssetId]: { bytes: pngBytes, ext: ".PNG" },
  });
  assert.equal(zipPkg.isZip, true);
  assert.equal(zipPkg.filename, "含图试卷-student.typ.zip");
  assert.equal(zipPkg.mimeType, "application/zip");
  assert.equal(zipPkg.assetCount, 3);
  assert.deepEqual(zipPkg.missingAssetIds, [missingAssetId]);

  const entries = await parseZip(zipPkg.bytes);
  assert.ok(entries["含图试卷-student.typ"]);
  assert.deepEqual(entries[`assets/${grpAssetId}.png`], pngBytes);
  assert.deepEqual(entries[`assets/${qAssetId}.jpg`], jpgBytes);
  assert.deepEqual(entries[`assets/${spAssetId}.png`], pngBytes);
  assert.equal(entries[`assets/${missingAssetId}.png`], undefined);

  const typInsideZip = new TextDecoder().decode(entries["含图试卷-student.typ"]);
  assert.match(typInsideZip, new RegExp(`#image\\("assets/${grpAssetId}\\.png"`));
  assert.match(typInsideZip, new RegExp(`#image\\("assets/${qAssetId}\\.jpg"`));
  assert.match(typInsideZip, new RegExp(`#image\\("assets/${spAssetId}\\.png"`));
  assert.doesNotMatch(typInsideZip, new RegExp(missingAssetId));

  // Case 3: only uncached image references -> plain .typ with missingAssetIds reported
  const missingOnlyPkg = buildTypstPackage(imgSnap, "全缺图.typ", {});
  assert.equal(missingOnlyPkg.isZip, false);
  assert.equal(missingOnlyPkg.filename, "全缺图.typ");
  assert.equal(missingOnlyPkg.assetCount, 0);
  assert.equal(missingOnlyPkg.missingAssetIds.length, 4);
});

test("No subject silently supplies a task, reading length, difficulty or question count",()=>{
  for(const subjectId of ["math","english","chinese","physics","chemistry","zj_science","zj_social","general"]){
    const prompt=buildAiQuestionPrompt({subjectId,topic:"巩固本单元"})
    assert.match(prompt,/巩固本单元/)
    assert.doesNotMatch(prompt,/180|260|中等|A\. |干扰项|共输出 5|分点表述/)
    assert.doesNotMatch(prompt,/arrive at the station/)
    assert.match(prompt,/\n\n【四、严格输出协议】/)
  }
})

test("English prompt anchors route by intent and parsePasteTextOffline supports fences, Chinese types, and rubric",()=>{
  const selfWrite=buildAiQuestionPrompt({subjectId:"english",extraRequirements:"自己写昨天晚上在干什么却总漏掉助动词，四道小练习"})
  assert.match(selfWrite,/看词写句 \| 看词写句/)
  assert.match(selfWrite,/评分：句子结构完整/)
  assert.doesNotMatch(selfWrite,/arrive at the station/)

  const passage=buildAiQuestionPrompt({subjectId:"english",extraRequirements:"1 篇阅读（3 题）+ 1 篇语法填空（5 空）+ 1 道短写作"})
  assert.match(passage,/语法填空 \| 语法填空/)
  assert.match(passage,/材料：[\s\S]*材料结束[\s\S]*组结束/)
  assert.doesNotMatch(passage,/arrive at the station/)

  const pasted=[
    "```text",
    "标题：校园小练",
    "大题：看词写句 | 看词写句 | 3",
    "说明：根据提示写句子。",
    "1. Emma / read / yesterday evening",
    "答案：Emma was reading yesterday evening.",
    "解析：合理即可。",
    "评分：时态正确；主谓一致",
    "```",
  ].join("\n")
  const parsed=parsePasteTextOffline(pasted,{subject_id:"english"})
  assert.equal(parsed.summary.unparsed_count,0)
  assert.equal(parsed.draft.sections[0].section_type,"writing")
  assert.deepEqual(parsed.draft.sections[0].groups[0].questions[0].rubric,["时态正确","主谓一致"])
})
