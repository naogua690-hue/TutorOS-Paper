import assert from "node:assert/strict";
import test from "node:test";
import { buildAuthoringBundle } from "../src/authoring/index.ts";
import { beginRepair, repairPrompt } from "../src/authoring/questionRepair.ts";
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
