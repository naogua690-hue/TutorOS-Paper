import test from "node:test";
import assert from "node:assert/strict";
import {apiFromEditedDraft,answerPlan,checkAnswerPlan,buildAuthoringBundle,buildRepairPrompt,type PaperSpec} from "../src/authoring/index.ts";
import {planPaper, unitPrompt} from "../src/generation/planner.ts";
import {assemble,checkUnit} from "../src/generation/assembler.ts";
import {requestUnit} from "../src/generation/executor.ts";
import {mergeFollowupRequirement,promptRequirement} from "../src/prompt.ts";
import {projectDocumentForAudience} from "../src/filter.ts";
import {parsePasteTextOffline} from "../src/parser.ts";

const requirement = "期末卷满分100分。\n【补充】材料采用图书馆主题。";
const junior = () => buildAuthoringBundle({subjectId:"english", grade:"七下", region:"浙江温州",
  mode:"综合试卷", requirement, minutes:90});

test("editing the teacher text cannot consume scope, protocol or previous units",()=>{
  const job = planPaper(junior().spec);
  for (const unit of job.plan) {
    const both = [unitPrompt(job), unitPrompt(job,true)];
    for (const prompt of both) {
      assert.equal(promptRequirement(prompt).value,requirement);
      const edited = mergeFollowupRequirement(prompt,"不要出现校名");
      assert.equal(promptRequirement(edited).value,requirement+"\n不要出现校名");
      assert.ok(prompt.includes("整卷时长：90 分钟"));
      assert.match(prompt,/只生成下列大题.*题号从 1 开始/);
      assert.doesNotMatch(prompt,/全卷连续题号|全卷共 \d+ 小题|全卷小题从 1|等于全卷小题总数|\(51\)____/);
      if (unit.index) assert.match(prompt,/前文摘要，仅供查重.*library/);
      if (unit.title.includes("语法")) {
        assert.match(prompt,/more beautiful、to do、don’t forget/);
        assert.doesNotMatch(prompt,/单词拼写每空一词|word_bank|ticket（|语法专项练习/);
      }
    }
    assert.equal(both[0].split("【三、")[1].split("【四、")[0],both[1].split("【三、")[1].split("【四、")[0]);
    assert.doesNotMatch(both[1],/JSON 输出时|section\.points|JSON 模式/);
    job.results.push("材料：Library books\n材料结束\n1. Example?\n答案：A\n解析：语法专项练习");
  }
  assert.equal(job.spec.requirement,requirement);
});

test("free requests filter by task, grade and teacher overrides without state leakage",()=>{
  const prompts = (subjectId:string, grade:string, requirement:string) => {
    const b=buildAuthoringBundle({subjectId,grade,requirement,minutes:15,targetTotal:23});
    assert.match(b.externalPrompt,/目标满分：23 分/);
    return b.apiPrompt + b.externalPrompt;
  };
  assert.doesNotMatch(prompts("math","四年级","口算和竖式，无需配图"),/diagram JSON|函数图像|平行弦/);
  assert.doesNotMatch(prompts("math","四年级","用线段图看图列式"),/force_diagram|二次函数图像/);
  assert.match(prompts("math","四年级","用线段图看图列式"),/"kind":"segment"/);
  for(const grade of ["五年级","高二","八年级"])
    assert.doesNotMatch(prompts("english",grade,"出一篇100词阅读理解，不要写作"),/160–220|220–320|写作题必须/);
  assert.doesNotMatch(prompts("biology","高一","实验数据分析"),/force_diagram|单灯串联|重力数值/);
  assert.match(prompts("chemistry","高一","配平方程式"),/化学方程式配平/);
  assert.doesNotMatch(prompts("physics","高二","受力实验"),/化学方程式配平/);
  assert.match(buildAuthoringBundle({subjectId:"math",grade:"高一",requirement:"自由出5道计算题"}).apiPrompt,/可用题型代码：choice/);
  assert.doesNotMatch(junior().apiPrompt,/可用题型代码：/);
  assert.match(junior().apiPrompt,/160–220/);
});

test("repair limits are the selected passage, variable scores or a single item",()=>{
  const {spec,summary} = junior();
  const sec = spec.sections[0];
  const req = {id:"fix",specId:spec.id,specRevision:1,targetSectionId:sec.id,
    targetGroupId:sec.groups[1].id,reason:"缺题",createdAt:"2026-12-27"};
  const group = buildRepairPrompt(spec,summary,{...req,scope:"group"});
  assert.match(group,/题号范围：4—7/);
  assert.match(group,/题量与分值：4 小题，共 8 分/);
  assert.ok(group.includes(requirement));
  const single = buildRepairPrompt(spec,summary,{...req,scope:"question"});
  assert.match(single,/只重做 1 题/);
  assert.doesNotMatch(single,/题量与分值：15|题号范围：1—15/);
});

test("only passage slots move on assembly, avoiding keys, math subparts and double shifts",()=>{
  const spec:PaperSpec = {id:"p",revision:1,version:1,subject:"english",requirement:"",sections:[
    {id:"a",title:"练习",type:"fill",groups:[{id:"a1",count:2,points:1}]},
    {id:"b",title:"语法填空",type:"grammar",groups:[{id:"b1",count:2,points:1,hasPassage:true}]},
    {id:"c",title:"解答题",type:"solution",groups:[{id:"c1",count:1,points:1}]},
  ]};
  const job=planPaper(spec);
  job.results.push("大题：练习 | fill | 1\n1. Warm\n答案：A\n2. Cool\n答案：B");
  const raw="大题：语法填空 | grammar | 1\n材料：\nWe [[1]] go __2__.\n材料结束\n1. [[1]]\n答案：will\n解析：位置 (1)____\n2. __2__\n答案：there\n组结束";
  assert.throws(()=>checkUnit(job,raw.replace("__2__","[[1]]")),/空号/);
  assert.throws(()=>checkUnit(job,raw.replace("go __2__", "go home")),/空数/);
  assert.equal(checkUnit(job,raw.replaceAll("[[1]]","[[3]]").replaceAll("__2__","__4__")),raw.replaceAll("[[1]]","[[3]]").replaceAll("__2__","__4__"));
  job.results.push(checkUnit(job,raw));
  job.results.push("大题：解答题 | solution | 1\n1. 求值 (1)____\n答案：3");
  const text = assemble(job);
  assert.match(text,/We \[\[3\]\] go __4__/);
  assert.match(text,/解析：位置 \(1\)____/);
  assert.match(text,/求值 \(1\)____/);
});

test("bank advisory never buys a redraw, fragment quota is explicit",async t=>{
  const calls:any[]=[];
  t.mock.method(globalThis,"fetch",async (_:string,init:RequestInit)=>{
    calls.push(JSON.parse(String(init.body)));
    return Response.json({text:"原稿",vocabulary_leaks:["gift"],vocabulary_retry_eligible:false});
  });
  const answer = await requestUnit("本段","english",new AbortController().signal,"gift",()=>true,undefined,{count:9,points:9});
  assert.equal(answer,"原稿");
  assert.equal(calls.length,1);
  assert.deepEqual(calls[0].limits,{fragment:true,count:9,points:9,priorPassages:"gift"});
});

test("offline projection guards mixed teacher keys and trims only a duplicate task tail",()=>{
  const raw="大题：练习 | fill | 1\n1. Warm\n答案：A\n大题：任务型阅读 | task_reading | 1\n说明：第2题回答问题。\n材料：\nA (1)____ B.\n(2)____\n材料结束\n2. (1)____\n答案：A\n3. Why?\n答案：B\n组结束";
  const doc = parsePasteTextOffline(raw,{subject_id:"english"}).draft;
  const snap = projectDocumentForAudience(doc,"student");
  assert.match(snap.sections[1].student_direction!,/第3题/);
  assert.doesNotMatch(snap.sections[1].groups[0].passage_body,/\(3\)/);
  doc.sections[1].title="参考答案与解析";
  assert.throws(()=>projectDocumentForAudience(doc,"student"),/分卷/);
});


test("switching an edited external prompt to API preserves teacher notes and replaces the format once",()=>{
  const b=buildAuthoringBundle({subjectId:"english",grade:"八下",requirement:"出3道句型转换"});
  const edited=b.externalPrompt.replace("出3道","出4道")+"\n保留我的主题";
  const outgoing=apiFromEditedDraft(edited,b.externalPrompt,b.spec);
  assert.match(outgoing,/出4道句型转换/);
  assert.match(outgoing,/保留我的主题/);
  assert.doesNotMatch(outgoing,/纯文本输出格式|试卷结束/);
  assert.equal(outgoing.match(/JSON 输出契约/g)?.length,1);
  assert.equal(apiFromEditedDraft(outgoing,b.externalPrompt,b.spec),outgoing);
});

test("single sentence instructions distinguish independent gaps from words in one gap",()=>{
  const req="出1道句型转换，每题两个独立空，每空限填一个单词。再出1道用括号中所给词正确形式填空的单句，需要填两个词。";
  const b=buildAuthoringBundle({subjectId:"english",grade:"八下",requirement:req});
  for(const prompt of [b.apiPrompt,b.externalPrompt]){
    assert.ok(prompt.includes("word | word"));
    assert.ok(prompt.includes("______ (原形)"));
    assert.ok(prompt.includes("word word"));
  }
  const raw="标题：随堂练习\n大题：练习 | fill | 2\n1. ___ he ___ it?\n答案：Does | see\n2. She ___ (be) here since May.\n答案：has been";
  const review=(text:string)=>checkAnswerPlan(parsePasteTextOffline(text,{subject_id:"english"}).draft,req);
  assert.equal(review(raw),"");
  assert.match(review(raw.replace("has been","is")),/第2题应有1空，每空2词/);
  assert.match(review(raw.replace("___ (be)","___ ___")),/第2题.*括号提示词/);
  assert.match(review(raw.replace("Does | see","Does see")),/第1题应有2空/);
  for(const ambiguous of ["出3道语篇题，每题2空","出1道填空，每题0空","2道选择，每题1空，再出1道写作","出1道填空，每题1空，每空不超过2词"]){
    assert.deepEqual(answerPlan(ambiguous),[]);
  }
});
