import test from "node:test";
import type { CheckIssue } from "../src/types.ts";
import assert from "node:assert/strict";
import { parsePasteTextOffline } from "../src/parser.ts";
import { importHint, appendPaper, removeBlockIssue } from "../src/importHints.ts";
import { computeNumbering } from "../src/numbering.ts";
import { externalPrompt, teachingBrief, buildAiQuestionPrompt, directPrompt, promptRequirement, supplementContext } from "../src/prompt.ts";

const quiz = "七年级英语小测\n一、填空题（每题2分）\n1. I ____ (go) home yesterday.\n答案：went\n2. She ____ (see) a bird yesterday.\n答案：saw";
const parse = (raw = quiz) => parsePasteTextOffline(raw).draft;

test("interaction: direct prompt keeps both ends and edits inside protocol, including blueprint", () => {
  const brief = teachingBrief("过去时", ["学科：英语"]);
  assert.equal(directPrompt(externalPrompt(brief)), brief);
  for (const full of [externalPrompt(brief), buildAiQuestionPrompt({
    subjectId: "english", mode: "blueprint", sections: [{sectionType:"fill", count:2, scoreEach:2}],
  })]) {
    const edited = "前段甲\n" + full + "\n末尾乙";
    const request = directPrompt(edited);
    assert.ok(request.startsWith("前段甲") && request.endsWith("末尾乙"));
    const middle = edited.replace("严格输出协议", "严格输出协议 · 手改丙");
    assert.equal(directPrompt(middle), middle);
    if (full.includes("共 2 题")) assert.match(request, /共 2 题/);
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
