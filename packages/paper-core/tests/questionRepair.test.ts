import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { parsePasteTextOffline } from "../src/parsing/parser.ts";
import { computeNumbering } from "../src/numbering.ts";
import { applyRepair, beginRepair, parseRepairText, repairHints, repairPrompt, repairRequests } from "../src/authoring/questionRepair.ts";
import type {PaperDocument} from "../src/types.ts";

const fixtures = JSON.parse(readFileSync(new URL("../../../tests/fixtures/k12_synthetic.json",import.meta.url),"utf8"));
function sample(id:string) {
  const f=fixtures.find((s:{case:string})=>s.case===id);
  const doc=parsePasteTextOffline(f.text,{subject_id:f.subject}).draft;
  doc.meta.id="sample";
  const sec=doc.sections[0],group=sec.groups[0],q=group.questions[0];
  return {doc,sec,group,q};
}

for (const f of fixtures) test("shared K12 fixture "+f.case,()=>{
  const {doc,q,group}=sample(f.case);
  const summary=computeNumbering(doc);
  assert.equal(doc.unparsed_blocks.length,0);
  assert.equal(summary.questionCount,1);
  assert.equal(summary.totalScore,f.points);
  assert.equal(q.answers.length,f.answers);
  assert.equal(q.rubric.length,f.rubric);
  assert.equal(doc.meta.minutes??null,f.minutes);
  if (f.case==="1B") assert.equal(group.passage_body.match(/____/g)?.length,7);
  if (f.case==="3B") assert.equal(q.subparts.length,5);
  if (f.case==="6B" || f.case==="2B") assert.ok(q.explanation && q.answers[0].includes("\n"));
});

test("6B: teacher-only paste, reordered multiline essay, undo-safe 50 points and 9 untouched questions",()=>{
  const {doc,q}=sample("6B");
  const extra=sample("4A").sec;
  extra.id="other"; extra.groups[0].id="others";
  extra.groups[0].questions=Array.from({length:9},(_,i)=>({...extra.groups[0].questions[0],id:"other"+i,points_value:i===0?6:3}));
  doc.sections.unshift(extra);
  const prior=structuredClone(doc);
  const task=beginRepair(doc,q.id,"teacher",["answers","rubric","explanation"]);
  assert.match(repairPrompt(task,"",false),/第10题 · 20分/);
  const patch=parseRepairText(task,"评分要点：\n1. 内容（5分）\n2. 结构（5分）\n3. 细节（5分）\n4. 语言（5分）\n答案：\n参考范文：\n甲\n乙\n解析：按时间写。");
  const next=applyRepair(doc,task,patch);
  assert.deepEqual(next.candidate.answers,["甲\n乙"]);
  assert.equal(next.candidate.rubric.length,4);
  assert.equal(next.candidate.stem,q.stem);
  assert.deepEqual(next.doc.sections[0],prior.sections[0]);
  assert.equal(computeNumbering(next.doc).totalScore,50);
  assert.deepEqual(doc,prior);
});

test("empty original still requires requested fields; unrequested and extra edits rejected",()=>{
  const {doc,q}=sample("6B");
  q.rubric=[];
  const task=beginRepair(doc,q.id,"teacher",["rubric"]);
  for (const patch of [{},{rubric:[]},{rubric:[" "]},{rubric:["合格"],stem:"偷改"},
    {rubric:["合格"],answers:["偷改"]},{rubric:["合格"],points_value:15},{rubric:["合格"],media:[]}])
    assert.throws(()=>applyRepair(doc,task,patch));
  for (const text of ["题干：另一题\n评分：甲","评分：甲\n分值：15","评分：甲\n评分：乙","评分：甲\n答案：偷改"])
    assert.throws(()=>applyRepair(doc,task,parseRepairText(task,text)));
  const rubric=["保留；标点\n答案：段内标签"];
  const merged=applyRepair(doc,task,{rubric}).candidate;
  assert.deepEqual(merged.rubric,rubric);
  assert.deepEqual(merged.answers,q.answers);
});

test("switch, hand edit, inherited points, shared images, passage and material identity invalidate late candidates",()=>{
  const {doc,q,group}=sample("1B");
  delete q.points_value;
  group.media=[{type:"image",asset_id:"a",alt:"示例"}];
  const task=beginRepair(doc,q.id,"teacher",["explanation"]);
  assert.throws(()=>beginRepair(doc,q.id,"replace",[]));
  const changes: ((d:PaperDocument)=>void)[]=[
    d=>{d.meta.id="another"},
    d=>{d.sections[0].groups[0].questions[0].stem="手改"},
    d=>{d.sections[0].score_each=15},
    d=>{d.sections[0].groups[0].media[0]={type:"image",asset_id:"b",alt:"示例"}},
    d=>{d.sections[0].groups[0].passage_body+="改动"},
    d=>{d.sections[0].groups[0].id="changed"},
    d=>{d.sections[0].groups[0].questions.push(q)},
  ];
  for(const mutate of changes){
    const modified=structuredClone(doc);
    mutate(modified);
    assert.throws(()=>applyRepair(modified,task,{explanation:"迟到"}));
  }
  doc.meta.revision++;
  group.questions.push({...q,id:"other",stem:"其他题的新内容"});
  const merged=applyRepair(doc,task,{explanation:"补充"}).doc;
  assert.deepEqual(merged.sections[0].groups[0].questions[1],group.questions[1]);
  assert.deepEqual(merged.sections[0].groups[0].media,group.media);
});

test("out-of-order requests and double submission: only the latest live signal may commit",async()=>{
  const r=repairRequests(),writes:string[]=[];
  const old=r.start();
  const late=Promise.resolve().then(()=>{if(r.current(old))writes.push("late")});
  const current=r.start();
  assert.ok(old.aborted);
  if(r.current(current)) writes.push("current");
  await late;
  r.cancel();
  assert.equal(r.current(current),false);
  assert.deepEqual(writes,["current"]);
});

test("replace is complete, rejects 20 to 15 and never inherits prior answers, rationale or rubric",()=>{
  const {doc,q}=sample("6B");
  const task=beginRepair(doc,q.id,"replace",[]);
  const patch={stem:"写一则活动通知。",answers:["新答案"],explanation:"新解析",rubric:["格式与正文（20分）"]};
  for (const key of Object.keys(patch))
    assert.throws(()=>applyRepair(doc,task,Object.fromEntries(Object.entries(patch).filter(([k])=>k!==key))));
  assert.throws(()=>applyRepair(doc,task,{...patch,points_value:15}));
  assert.throws(()=>applyRepair(doc,task,{...patch,stem:"微写作（15分）"}));
  assert.throws(()=>parseRepairText(task,"大题：微写作 | writing | 15\n1. 另一题\n答案：示例\n解析：略"));
  assert.equal(applyRepair(doc,task,parseRepairText(task,fixtures.find((f:{case:string})=>f.case==="6B").text.split("\n").slice(1).join("\n").replace("校园见闻","自然景色"))).candidate.rubric.length,4);
  const raw="1. 写一则活动通知。\n答案：新答案\n解析：新解析\n评分：格式与正文（20分）";
  assert.throws(()=>parseRepairText(task,raw.replace("1. ","1. （15分）")));
  assert.throws(()=>parseRepairText(task,raw+"\n2. 第二题\n答案：B"));
  const merged=applyRepair(doc,task,parseRepairText(task,raw)).candidate;
  assert.deepEqual(merged.answers,patch.answers);
  assert.equal(merged.explanation,patch.explanation);
  assert.deepEqual(merged.rubric,patch.rubric);
  assert.equal(merged.id,q.id);
  assert.equal(merged.span,undefined);
});

test("option count, keys and answer must match the independent replacement",()=>{
  const {doc,q}=sample("4A");
  q.options=[{key:"A",text:"1"},{key:"B",text:"2"}];
  const task=beginRepair(doc,q.id,"replace",[]);
  const patch={stem:"选出偶数",options:["2","3"],answers:["A"],explanation:"2 是偶数"};
  assert.throws(()=>applyRepair(doc,task,{...patch,options:["2"]}));
  assert.throws(()=>applyRepair(doc,task,{...patch,answers:["C"]}));
  assert.deepEqual(applyRepair(doc,task,patch).candidate.options,[{key:"A",text:"2"},{key:"B",text:"3"}]);
});

test("inline marks belong to each part, with a separate total or a section default",()=>{
  for (const stem of ["（1）概括。（4分）（2）分析。（6分）（3）评价。（4分）",
      "根据材料：(1)概括(4分) (2)分析(6分)(3)评价(4分)（本题共14分）"]) {
    const doc=parsePasteTextOffline("标题：练习\n大题：材料分析 | 阅读理解 | 14\n1. "+stem+"\n答案：甲|乙|丙",{subject_id:"history"}).draft;
    const q=doc.sections[0].groups[0].questions[0];
    assert.deepEqual(q.subparts.map(p=>p.points_value),[4,6,4]);
    assert.equal(computeNumbering(doc).totalScore,14);
    assert.equal(q.points_value,stem.includes("本题")?14:undefined);
  }
});

test("repairHints surfaces blocking rubric/media/error issues during preview while ignoring other questions",()=>{  const hints=repairHints([
    {level:"warning",code:"rubric_score_mismatch",entity_id:"q_6",field:"rubric",message:"分值不一致"},
    {level:"warning",code:"dangling_figure_ref",entity_id:"q_6",field:"media",message:"缺少配图"},
    {level:"error",code:"broken_math",entity_id:"q_6",field:"stem",message:"公式错误"},
    {level:"warning",code:"choice_answer_bias",entity_id:"q_6",field:"answers",message:"全选A"},
    {level:"warning",code:"rubric_score_mismatch",entity_id:"q_9",field:"rubric",message:"他题告警"}
  ],"q_6");
  assert.deepEqual(hints,["分值不一致","缺少配图","公式错误"]);
});
