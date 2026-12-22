import test from "node:test";
import type { CheckIssue } from "../src/types.ts";
import assert from "node:assert/strict";
import { parsePasteTextOffline } from "../src/parser.ts";
import { importHint, appendPaper, removeBlockIssue, describeReviewIssues } from "../src/importHints.ts";
import { computeNumbering } from "../src/numbering.ts";
import { externalPrompt, teachingBrief, buildAiQuestionPrompt, directPrompt, inferSubjectFromText, mergeFollowupRequirement, promptRequirement, regionSpecContextLine, supplementContext } from "../src/prompt.ts";

const quiz = "七年级英语小测\n一、填空题（每题2分）\n1. I ____ (go) home yesterday.\n答案：went\n2. She ____ (see) a bird yesterday.\n答案：saw";
const parse = (raw = quiz) => parsePasteTextOffline(raw).draft;

test("interaction: direct prompt keeps both ends and edits inside protocol, including blueprint", () => {
  const brief = teachingBrief("过去时", ["学科：英语", regionSpecContextLine("本地测试", "示例教材", "1. 阅读2篇\n2. 写作1篇")]);
  const fullExt = externalPrompt(brief);
  const directExt = directPrompt(fullExt);
  // External copy keeps anchor and output protocol intact.
  assert.match(fullExt, /【三、极简好题示范锚点】/);
  assert.match(fullExt, /【四、严格输出协议】/);
  // Direct JSON payload strips anchor and output protocol, keeping requirements, redlines and region spec.
  assert.doesNotMatch(directExt, /【三、极简好题示范锚点】/);
  assert.doesNotMatch(directExt, /【四、严格输出协议】/);
  assert.match(directExt, /【一、需求锁定】/);
  assert.match(directExt, /【二、学科实操硬红线】/);
  assert.match(directExt, /阅读2篇/);
  assert.match(directExt, /过去时/);
  assert.ok(directExt.length < brief.length);
  assert.ok(directExt.length < fullExt.length * 0.65);
  assert.equal(directPrompt(brief), directExt);

  // Edited anchor is teacher text and must be kept verbatim.
  const editedAnchor = brief.replace("日常英语小练", "老师自改锚点");
  assert.equal(directPrompt(editedAnchor), editedAnchor);

  const blueprintFull = buildAiQuestionPrompt({
    subjectId: "english", mode: "blueprint", topic: "时态",
    sections: [{sectionType:"fill", count:2, scoreEach:2}, {sectionType:"reading", count:3, scoreEach:2}],
  });
  // External blueprint keeps trailing plain-text template intact.
  assert.match(blueprintFull, /大题：填空题 \| 填空题 \| 2（共 2 题）/);
  assert.match(blueprintFull, /材料：\n<连贯短文>\n材料结束\n组结束/);

  for (const full of [fullExt, blueprintFull]) {
    const edited = "前段甲\n" + full + "\n末尾乙";
    const request = directPrompt(edited);
    assert.ok(request.startsWith("前段甲") && request.endsWith("末尾乙"));
    assert.doesNotMatch(request, /【三、极简好题示范锚点】/);
    assert.doesNotMatch(request, /【四、严格输出协议】/);
    assert.doesNotMatch(request, /大题：填空题 \| 填空题 \| 2（共 2 题）/);
    assert.doesNotMatch(request, /<连贯短文>/);
    const middle = edited.replace("严格输出协议", "严格输出协议 · 手改丙");
    assert.equal(directPrompt(middle), middle);
    if (full.includes("共 5 题")) {
      assert.match(request, /填空题 2 题/);
      assert.match(request, /阅读理解 3 题/);
      assert.match(request, /共 5 题/);
    }
  }
});

test("interaction: adopting a title and score in either order preserves raw source and answers", () => {
  for (const index of [0, 1]) {
    const doc = parse();
    const one = importHint(doc, index)!.apply();
    const adopted = importHint(one, 0)!.apply();
    assert.equal(adopted.meta.title, "七年级英语小测");
    assert.equal(adopted.meta.subject_id, "english");
    assert.equal(adopted.meta.grade, "七年级");
    assert.equal(adopted.sections[0].section_type, "fill");
    assert.equal(adopted.sections[0].groups[0].questions[0].qtype, "fill");
    assert.equal(adopted.sections[0].groups[1].questions[0].answers[0], "saw");
    assert.equal(adopted.unparsed_blocks.length, 0);
    assert.equal(adopted.sources[0].raw_source, quiz);
    assert.equal(computeNumbering(JSON.parse(JSON.stringify(adopted))).totalScore, 4);
    assert.equal(computeNumbering(adopted).questionCount, 2);
    assert.equal(doc.unparsed_blocks.length, 2);
    assert.equal(computeNumbering(doc).totalScore, 0);
  }
});

test("interaction: no inferred marks for practice, ambiguous totals or mixed headings", () => {
  assert.equal(parse("1. 明天去哪儿？").unparsed_blocks.length, 0);
  assert.equal(importHint(parse(quiz.replace("每题2分","共2分")),1), undefined);
  assert.equal(importHint(parse(quiz + "\n二、选择题（每题5分）\n3. What?"),1), undefined);
  assert.equal(parse("没有题号的散文").unparsed_blocks[0].raw,"没有题号的散文");
  assert.equal(computeNumbering(importHint(parse(quiz.replace("每题2分","每小题 1.5 分")),1)!.apply()).totalScore,3);
});

test("interaction: supplement context reaches external and direct prompts without answer keys", () => {
  const doc = importHint(importHint(parse(),0)!.apply(),0)!.apply();
  const full = externalPrompt(teachingBrief("判断题再加5道", [supplementContext(doc)]));
  for (const text of [full, directPrompt(full)]) {
    for (const part of ["七年级英语小测","学科：英语","年级：七年级","填空题","2 题","yesterday","判断题再加5道"])
      assert.ok(text.includes(part), part);
    assert.ok(!text.includes("went") && !text.includes("saw"));
  }
});

test("interaction: appended issues point to new entities and continuous numbering", () => {
  const incoming = parse("1. 缺答案");
  const group = incoming.sections[0].groups[0];
  const result = appendPaper(parse(),incoming,[{level:"error",code:"missing_answer",
    entity_id:group.questions[0].id,group_id:group.id,question_no:1,message:"第 1 题缺答案",field:"answers"}]);
  const added = result.doc.sections[1].groups[0];
  assert.equal(result.issues[0].entity_id,added.questions[0].id);
  assert.equal(result.issues[0].group_id,added.id);
  assert.equal(result.issues[0].question_no,3);
  assert.equal(result.issues[0].message,"第 3 题缺答案");
  assert.notEqual(group.id,added.id);
  assert.deepEqual(removeBlockIssue([{...result.issues[0],code:"unparsed_block"},...result.issues],0,incoming,incoming),result.issues);
});

test("interaction: explicit metadata wins over grade in an example paper title", () => {
  const doc = parse("标题：九年级数学阶段测验\n大题：计算 | 计算题 | 3\n1. 3+2");
  assert.match(supplementContext(doc), /年级：九年级/);
  doc.meta.grade = "八年级";
  assert.match(supplementContext(doc), /年级：八年级/);
});

test("interaction: compact editor preserves notes, multiline requirements and renamed headings", () => {
  const full = "前段甲\n" + externalPrompt(teachingBrief("过去时\n不要重复", [])) + "\n末尾乙";
  assert.equal(promptRequirement(full).value, "过去时\n不要重复");
  assert.equal(promptRequirement(full).update("改题"), full.replace("过去时\n不要重复","改题"));
  const renamed = full.replace("【二、","【老师编辑、");
  assert.equal(promptRequirement(renamed).update("新主题"), renamed.replace("过去时","新主题"));
  const blank = externalPrompt(teachingBrief("", ["七年级"]));
  assert.equal(promptRequirement(promptRequirement(blank).update("补充")).value,"补充");
});

test("interaction: adopting marks clears only resolved missing-score warnings before save", () => {
  const doc = parse();
  const [a,b] = doc.sections[0].groups.map(g => g.questions[0].id);
  const missing: CheckIssue = { level:"warning", code:"score_check", entity_id:a, field:"points_value",
    message:"第 1 题：该题缺少分值（题分、大题每题分及分问分均未设置），请核对。" };
  const block = {...missing, code:"unparsed_block", entity_id:"unparsed_0"};
  const unrelated = [{...missing, entity_id:"other"}, {...missing, message:"题分与分问分值之和冲突，请核对。"}];
  const scores = [missing, {...missing, entity_id:b}, {...missing, code:"missing_score", entity_id:doc.sections[0].id}];
  const issues = [block, {...block, entity_id:"unparsed_1"}, ...scores, ...unrelated];
  const titled = importHint(doc,0)!.apply();
  const remaining = removeBlockIssue(issues,0,doc,titled);
  assert.deepEqual(remaining,[block,...scores,...unrelated]);
  const marked = importHint(titled,0)!.apply();
  assert.deepEqual(removeBlockIssue(remaining,0,titled,marked),unrelated);
  assert.equal(appendPaper(doc,titled,remaining).issues[0].entity_id,"unparsed_2");
});

test("wave3: standalone 每题2分 line offers one-click score adoption and clears warnings", () => {
  for (const scoreLine of ["每题2分", "每题 2 分", "（每题 2 分）"]) {
    const raw = `七年级数学小测\n${scoreLine}\n1. 计算 1+1。\n答案：2\n2. 计算 2+2。\n答案：4`;
    const doc = parse(raw);
    const hint = importHint(doc, 1);
    assert.ok(hint, scoreLine);
    assert.equal(hint.label, "每题设为 2 分");
    const [qa, qb] = doc.sections[0].groups.map(g => g.questions[0].id);
    const missingA: CheckIssue = { level: "warning", code: "score_check", entity_id: qa, field: "points_value", message: "第 1 题：该题缺少分值，请核对。" };
    const missingB: CheckIssue = { level: "warning", code: "score_check", entity_id: qb, field: "points_value", message: "第 2 题：该题缺少分值，请核对。" };
    const unparsed0: CheckIssue = { level: "warning", code: "unparsed_block", entity_id: "unparsed_0", field: "raw", message: "未归位0" };
    const unparsed1: CheckIssue = { level: "warning", code: "unparsed_block", entity_id: "unparsed_1", field: "raw", message: "未归位1" };
    const scored = hint.apply();
    assert.equal(computeNumbering(scored).totalScore, 4);
    assert.equal(scored.unparsed_blocks.length, 1);
    const remaining = removeBlockIssue([unparsed0, unparsed1, missingA, missingB], 1, doc, scored);
    assert.deepEqual(remaining, [unparsed0]);
  }
  assert.equal(importHint(parse("每题2分\n1. A\n二、选择题（每题5分）\n2. B"), 0), undefined);
});

test("wave3: clarify follow-up merges into requirement header and re-infers subject", () => {
  const initial = "帮我出几道期中复习题";
  const reply = "老师补充：初一数学有理数加减混合运算，来4道计算题";
  assert.equal(inferSubjectFromText(initial), undefined);
  const inferred = inferSubjectFromText(initial + "\n" + reply);
  assert.equal(inferred, "math");

  const full = "前段甲\n" + externalPrompt(teachingBrief(initial, [])) + "\n末尾乙";
  const merged = mergeFollowupRequirement(full, reply, inferred);
  const direct = directPrompt(merged);
  assert.ok(direct.startsWith("前段甲") && direct.endsWith("末尾乙"));
  assert.match(direct, /学科：数学/);
  const reqIdx = direct.indexOf("【本次教师原话，最高优先】");
  const replyIdx = direct.indexOf(reply);
  const redlineIdx = direct.indexOf("【二、学科实操硬红线】");
  assert.ok(reqIdx >= 0 && reqIdx < replyIdx && replyIdx < redlineIdx);
  assert.equal(promptRequirement(merged).value, `${initial}\n${reply}`);
});

test("wave3: supplementContext summarizes up to 15 stems per section and requests TF balance", () => {
  const lines = ["标题：社会随堂练习", "大题：判断题 | 判断题 | 2"];
  for (let i = 1; i <= 17; i++) {
    lines.push(`${i}. 这是第${i}道用于检验去重摘要长度与覆盖范围的判断题干内容测试。`);
    lines.push("答案：" + (i % 2 === 0 ? "正确" : "错误"));
  }
  const doc = parse(lines.join("\n"));
  const ctx = supplementContext(doc);
  for (let i = 1; i <= 15; i++) {
    assert.ok(ctx.includes(`${i}. 这是第${i}道`), `missing question ${i}`);
  }
  assert.ok(!ctx.includes("16. 这是第16道"));
  assert.match(ctx, /另有 2 题略/);
  assert.match(ctx, /不重复已有小题/);
  assert.match(ctx, /兼顾“正确”与“错误”/);
  assert.ok(!ctx.includes("答案："));
});

test("p1-4: describeReviewIssues maps locate targets, removes raw codes, and updates after adopt", () => {
  const doc = parse();
  const sec = doc.sections[0];
  const grp = sec.groups[0];
  const q1 = grp.questions[0];
  const q2 = sec.groups[1].questions[0];
  const issues: CheckIssue[] = [
    { level: "warning", code: "unparsed_block", entity_id: "unparsed_0", field: "raw", message: "未归位卷名" },
    { level: "error", code: "missing_answer", entity_id: q1.id, field: "answers", message: "missing_answer: 第 1 题缺答案" },
    { level: "warning", code: "score_check", entity_id: q2.id, field: "points_value", message: "第 2 题缺少分值，请核对。" },
    { level: "warning", code: "empty_stem", entity_id: "missing-id", group_id: grp.id, field: "stem", message: "" },
    { level: "warning", code: "missing_score", entity_id: sec.id, field: "score_each", message: "大题缺少分值" },
    { level: "warning", code: "custom_note", entity_id: "orphan", field: "meta", message: "请确认试卷年级" },
  ];

  const described = describeReviewIssues(doc, issues);
  assert.equal(described.length, 5);
  assert.equal(described[0].targetId, q1.id);
  assert.equal(described[0].targetLabel, "第 1 题");
  assert.equal(described[0].message, "第 1 题缺答案");
  assert.doesNotMatch(described[0].message, /missing_answer/);
  assert.equal(described[1].targetId, q2.id);
  assert.equal(described[1].targetLabel, "第 2 题");
  assert.equal(described[2].targetId, grp.id);
  assert.match(described[2].targetLabel, /题组/);
  assert.equal(described[2].message, "题干内容为空");
  assert.equal(described[3].targetId, sec.id);
  assert.equal(described[4].targetId, null);
  assert.equal(described[4].targetLabel, "");

  // Adopting the score heading removes the resolved missing-score warnings from describeReviewIssues.
  const titled = importHint(doc, 0)!.apply();
  const afterTitle = removeBlockIssue(issues, 0, doc, titled);
  const scored = importHint(titled, 0)!.apply();
  const afterScore = removeBlockIssue(afterTitle, 0, titled, scored);
  const remaining = describeReviewIssues(scored, afterScore);
  assert.deepEqual(remaining.map((r) => r.message), ["第 1 题缺答案", "题干内容为空", "请确认试卷年级"]);
});
