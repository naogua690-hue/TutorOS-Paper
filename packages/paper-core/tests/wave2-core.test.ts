import assert from "node:assert/strict";
import test from "node:test";
import {buildAuthoringBundle} from "../src/authoring/index.ts";
import {extractPriorSummary, planPaper, unitPrompt} from "../src/generation/planner.ts";
import {snapshotToTypstSource} from "../src/typst.ts";
import {isPassageInlineBlankOnly} from "../src/constants.ts";

function bundle(subjectId:string,grade:string,requirement="",region="浙江") {
  return buildAuthoringBundle({subjectId,grade,region,requirement,mode:"综合试卷"});
}

test("regional blueprints respect explicit stage and teacher totals",()=>{
  for(const [subject,grade,req,total] of [
    ["math","三年级","数学100分",100],["math","高一","数学 150 分",150],
    ["english","五年级","60分，不要作文",60],["chinese","四年级","",undefined],
    ["english","高二","",undefined],["physics","高一","实验",undefined],
  ] as const){
    const b=bundle(subject,grade,req);
    assert.equal(b.spec.sections.length,0);
    assert.equal(b.spec.targetTotal,total);
    assert.doesNotMatch(b.apiPrompt,/锁定卷面结构|写作题必须/);
  }
  assert.equal(bundle("math","小学三年级","","广东").spec.sections.length,0);
  assert.equal(bundle("english","七下","","温州").spec.blueprintSource?.id,"zhejiang.english.zhongkao_written");
  assert.ok(bundle("math","九上").spec.blueprintSource);
  const b=bundle("english","七下","满分60分，不要作文");
  assert.equal(b.summary.totalPoints,80);
  assert.match(b.summary.targetTotalConflict!,/60.*80/);
  assert.doesNotMatch(b.externalPrompt,/锁定卷面结构/);
  assert.throws(()=>planPaper(b.spec),/60/);
  assert.equal(bundle("math","九上","全卷共12题").spec.sections.length,0);
  assert.equal(bundle("math","九上","每题5分，90分钟").spec.targetTotal,undefined);
});

test("each emitted unit retains global rules in both channels",()=>{
  for(const subject of ["english","math","science","chinese","social"]){
    const job=planPaper(bundle(subject,"九年级").spec);
    assert.ok(job.plan.length>1);
    for(const unit of job.plan){
      for(const external of [false,true]){
        const prompt=unitPrompt(job,external);
        assert.match(prompt,/主题隔离硬约束/);
        assert.match(prompt,/难度梯度约束/);
        assert.ok(prompt.includes(unit.title));
        if(subject!=="english") assert.doesNotMatch(prompt,/完形材料/);
      }
      job.results.push("1. 前题\n答案：示例");
    }
  }
});

test("prior summary pairs options with answers and preserves evidence",()=>{
  const note=extractPriorSummary([
    "材料：Green Street Library\n10. Why clean the street?\nA. Warm\nC. To show respect for others.\n答案：C\n解析：直接定位",
    "材料：Sunny playground\n21. (1)____\nA. rainy B. fine C. snowy D. windy\n答案：B\n解析：语境推断",
    "19. 半径10，AB=16，CD=12\n答案：2 或 14\n解析：同侧与异侧分类讨论",
  ]);
  for(const word of ["Library","respect for others","playground","fine","语境推断","AB=16","2 或 14","分类讨论"]) assert.ok(note.includes(word));
  assert.doesNotMatch(note,/____|答:B/);
});

test("methods allow teacher alternatives and distinguish equivalent answers",()=>{
  const en=bundle("english","七下","只考细节理解");
  for(const text of [en.apiPrompt,en.externalPrompt]){
    assert.match(text,/只考细节理解/);
    assert.match(text,/教师指定优先/);
    assert.match(text,/遮文盲猜/);
    assert.match(text,/等价答案/);
    assert.match(text,/仅多空用/);
  }
  assert.match(bundle("math","九上").apiPrompt,/建模与反验/);
  assert.match(bundle("science","八上").externalPrompt,/变量控制与误差诊断/);
  assert.match(bundle("physics","高一","实验").apiPrompt,/学生可见条件/);
  assert.doesNotMatch(bundle("math","九上").externalPrompt,/遮文盲猜/);
  assert.ok(en.methods.flatMap(m=>m.instructions??[]).join("").length<2500);
});

test("inline clues deduplicate only at the same blank",()=>{
  const q={stem:"(45)____ (兴奋的)"};
  assert.ok(isPassageInlineBlankOnly(q,"I was (45)____ (兴奋的)"));
  assert.ok(!isPassageInlineBlankOnly(q,"I was (46)____ (兴奋的)"));
  assert.ok(!isPassageInlineBlankOnly(q,"I was (45)____ (开心的)"));
});

test("Typst letter lines precede the closing and replace placeholder lines",()=>{
  const src=snapshotToTypstSource({
    audience:"student",total_score:20,
    meta:{title:"短练",grade:"七年级",subject_id:"english"},
    sections:[{display_heading:"写作",section_type:"writing",groups:[{
      word_bank:[],media:[],questions:[{
        stem:"写70词。\nDear Peter,\nMy weekend\n____________________\nYours,\nLi Hua",
        options:[],media:[],subparts:[],
      }],
    }]}],
  } as never);
  assert.ok(src.indexOf("weekend") < src.lastIndexOf("#line(length: 100%"));
  assert.ok(src.lastIndexOf("#line(length: 100%") < src.indexOf("Yours"));
  assert.ok(!src.includes("____________________"));
});

test("empty region infers explicit province/city from requirement without overriding manual region or crossing stages",()=>{
  const enWenzhou = buildAuthoringBundle({
    subjectId: "english",
    grade: "七下",
    region: "",
    requirement: "浙江温州，七年级下册英语期末模拟卷",
    mode: "综合试卷",
  });
  assert.equal(enWenzhou.spec.blueprintSource?.id, "zhejiang.english.zhongkao_written");
  assert.ok(enWenzhou.spec.sections.length > 0);

  const mathHangzhou = buildAuthoringBundle({
    subjectId: "math",
    grade: "九上",
    region: "",
    requirement: "浙江杭州，九年级上册数学期末卷",
    mode: "综合试卷",
  });
  assert.ok(mathHangzhou.spec.blueprintSource);
  assert.ok(mathHangzhou.spec.sections.length > 0);

  const enWenzhouShort = buildAuthoringBundle({
    subjectId: "english",
    grade: "七下",
    region: "",
    requirement: "温州七下英语期末模拟卷",
    mode: "综合试卷",
  });
  assert.equal(enWenzhouShort.spec.blueprintSource?.id, "zhejiang.english.zhongkao_written");

  const mathNingboShort = buildAuthoringBundle({
    subjectId: "math",
    grade: "九上",
    region: "",
    requirement: "宁波九上数学",
    mode: "综合试卷",
  });
  assert.ok(mathNingboShort.spec.blueprintSource);
  assert.ok(mathNingboShort.spec.sections.length > 0);

  // Explicit manual region must never be overwritten by requirement text
  const manualOverride = buildAuthoringBundle({
    subjectId: "english",
    grade: "七下",
    region: "江苏南京",
    requirement: "浙江温州，七年级下册英语期末模拟卷",
    mode: "综合试卷",
  });
  assert.equal(manualOverride.spec.region, "江苏南京");
  assert.equal(manualOverride.spec.sections.length, 0);
  assert.equal(manualOverride.spec.blueprintSource, undefined);

  // Cross-stage protection must remain 100% effective
  const primary = buildAuthoringBundle({
    subjectId: "english",
    grade: "五年级",
    region: "",
    requirement: "浙江温州，小学五年级英语期末卷",
    mode: "综合试卷",
  });
  assert.equal(primary.spec.sections.length, 0);
  assert.equal(primary.spec.blueprintSource, undefined);

  const senior = buildAuthoringBundle({
    subjectId: "math",
    grade: "高一",
    region: "",
    requirement: "浙江杭州，高一数学期末卷",
    mode: "综合试卷",
  });
  assert.equal(senior.spec.sections.length, 0);
  assert.equal(senior.spec.blueprintSource, undefined);

  // No explicit province/city must not guess a region
  const noRegion = buildAuthoringBundle({
    subjectId: "english",
    grade: "七下",
    region: "",
    requirement: "七年级下册英语期末模拟卷，重点考查一般过去时",
    mode: "综合试卷",
  });
  assert.equal(noRegion.spec.sections.length, 0);
  assert.equal(noRegion.spec.blueprintSource, undefined);
});
