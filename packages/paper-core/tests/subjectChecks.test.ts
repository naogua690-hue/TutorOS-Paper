import assert from "node:assert/strict";
import test from "node:test";
import { buildAuthoringBundle } from "../src/authoring/index.ts";
import { answerLines, applyRepair, beginRepair, canEditAnswers, parseRepairText, repairPrompt } from "../src/authoring/questionRepair.ts";
import { parsePasteTextOffline } from "../src/parsing/parser.ts";

for (const [subjectId, requirement, expected, excluded] of [
  ["chemistry", "实验数据表和控制变量探究", "仅目标变量不同", "起止年代"],
  ["chinese", "现代文阅读和微写作", "只按这两项", "零值组"],
  ["history", "时间轴与材料分析", "起止年代", "干扰项归因"],
  ["math", "选择题、应用题", "等价综合列式", "零值组"],
]) {
  test(subjectId+" uses the same scoped checks with and without JSON",()=>{
    const bundle=buildAuthoringBundle({subjectId, requirement, region:"其他", mode:"随堂小测"});
    for (const prompt of [bundle.apiPrompt,bundle.externalPrompt]) {
      assert.ok(prompt.includes(expected));
      assert.ok(!prompt.includes(excluded));
      if (subjectId==="math") assert.match(prompt,/按该错法实际算一遍/);
    }
    if (subjectId==="history") {
      assert.match(bundle.apiPrompt,/subparts.*stem,points/);
      assert.doesNotMatch(bundle.externalPrompt,/subparts/);
    }
  });
}

test("a drill stays concise and repair preserves the part marks",()=>{
  const drill=buildAuthoringBundle({subjectId:"math",requirement:"出十道口算题"});
  assert.doesNotMatch(drill.apiPrompt,/综合列式|干扰项归因/);
  const doc=parsePasteTextOffline("大题：实验探究 | 简答题 | 6\n1. 根据实验数据回答。（1）选组。（2分）（2）解释。（4分）\n答案：甲|乙",{subject_id:"chemistry"}).draft;
  const q=doc.sections[0].groups[0].questions[0];
  const repair=beginRepair(doc,q.id,"teacher",["rubric"]);
  for(const api of [true,false]) {
    const prompt=repairPrompt(repair,"",api);
    assert.match(prompt,/多组成立，注明任答/);
    assert.match(prompt,/（1）选组。（2分）\n（2）解释。（4分）/);
    assert.doesNotMatch(prompt,/明确问任举/);
  }
});

test("numbered answer cases stay nested, an extra parent still needs review",()=>{
  const raw="大题：综合 | 解答题 | 8\n1. 已知条件。（1）求值。（3分）（2）分类。（5分）\n答案：（1）甲\n  （2）分情况：\n  ①正数\n  ②负数\n  ";
  for(const last of ["所以共有两解。","（3）第三问","另一个答案"]) {
    const q=parsePasteTextOffline(raw+last+"\n解析：分类讨论。",{subject_id:"math"}).draft.sections[0].groups[0].questions[0];
    assert.equal(q.answers.length,last.startsWith("所以") ? 2 : 5);
    assert.ok(q.answers.join("\n").includes("②负数") && q.answers.at(-1)?.endsWith(last));
  }
});

test("only aligned multipart answers can be repaired, with evidence for this question only",()=>{
  const doc=parsePasteTextOffline("大题：材料 | 简答题 | 6\n1. 根据材料。（1）概括阶段。（2分）（2）解释。（4分）\n答案：甲|乙\n解析：注明依据。",{subject_id:"history"}).draft;
  const q=doc.sections[0].groups[0].questions[0];
  const original=structuredClone(doc);
  const task=beginRepair(doc,q.id,"teacher",["answers"],[
    {level:"warning",entity_id:q.id,field:"answers",code:"period_coverage",message:"核对起始时间"},
    {level:"warning",entity_id:"other",field:"answers",code:"period_coverage",message:"无关题目"},
  ]);
  for (const api of [true,false]) {
    const text=repairPrompt(task,"",api);
    assert.match(text,/核对起始时间/);
    assert.doesNotMatch(text,/无关题目/);
  }
  for (const answers of [["（1）甲"],["甲","乙"],["（2）乙","（1）甲"],["（1）甲","（2）"],
      ["（1）甲","（1）乙"],["（1）甲\n（2）丙","（2）乙"]]) {
    assert.throws(()=>applyRepair(doc,task,{answers}));
  }
  const patch=parseRepairText(task,"答案：（1）修订甲|（2）修订乙");
  const candidate=applyRepair(doc,task,patch).candidate;
  assert.deepEqual(candidate.answers,["（1）修订甲","（2）修订乙"]);
  assert.deepEqual(candidate.subparts,q.subparts);
  assert.deepEqual(doc,original);
  q.subparts[0].answers=["已有"];
  assert.ok(!canEditAnswers(q));
  assert.throws(()=>beginRepair(doc,q.id,"teacher",["answers"]));
  q.answers=[];
  const nested=beginRepair(doc,q.id,"teacher",["answers"]);
  const revised=applyRepair(doc,nested,patch).candidate;
  assert.deepEqual(revised.answers,[]);
  assert.deepEqual(revised.subparts.map(p=>p.answers),[["修订甲"],["修订乙"]]);
  assert.deepEqual(answerLines(revised),candidate.answers);
  const labelled=structuredClone(q);
  labelled.subparts[0].answers=["（2）错位"];
  assert.ok(!canEditAnswers(labelled));
  labelled.subparts[0].answers=["（1）甲"];
  assert.equal(answerLines(labelled)[0],"（1）甲");
  q.subparts[1].points_value=3;
  assert.throws(()=>applyRepair(doc,nested,patch),/变化/);
});
