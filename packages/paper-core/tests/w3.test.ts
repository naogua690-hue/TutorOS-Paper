import test from "node:test";
import assert from "node:assert/strict";
import {parsePasteTextOffline} from "../src/parser.ts";
import {lockQuestion,replaceLocked} from "../src/generation/patches.ts";
import {planPaper,unitPrompt} from "../src/generation/planner.ts";
import {assemble,checkUnit,reviewPaper} from "../src/generation/assembler.ts";
import {createJob} from "../src/generation/jobs.ts";
import {execute} from "../src/generation/executor.ts";
import {filterMediaForAudience,withCaption} from "../src/filter.ts";
import {emptyLayer,encodeLayer,readLayer} from "../src/overlay.ts";
import {computeNumbering} from "../src/numbering.ts";

const parse=(text:string)=>parsePasteTextOffline(text).draft;
const sample="大题：阅读|reading|3\n材料：\nThis is a passage.\n材料结束\n1. Which?\n答案：a\n2. How?\n答案：b\n组结束";
test("reading patch pins identity and all unsaved values, retains passage, sources and sibling",()=>{
  const doc=parse(sample), original=structuredClone(doc);
  const g=doc.sections[0].groups[0],q=g.questions[0];
  const lock=lockQuestion(doc,q.id);
  const candidate=parse("1. Why?\n答案：OK");
  const next=replaceLocked(doc,lock,candidate);
  const group=next.sections[0].groups[0];
  assert.deepEqual(doc,original);
  assert.equal(group.passage_body,g.passage_body);
  assert.deepEqual(group.questions[1],g.questions[1]);
  assert.equal(group.questions[0].id,q.id);
  assert.equal(group.questions[0].points_value,3);
  assert.equal(next.sources.at(-1)?.id,group.questions[0].span?.source_id);
  assert.throws(()=>replaceLocked(doc,lock,parse("材料：\nAnother\n材料结束\n1. Why?\n答案：OK")),/锁定/);
  for(const change of [(d:any)=>d.meta.revision++, (d:any)=>d.meta.version_digest="new", (d:any)=>d.meta.id="new",()=>q.stem="edit"]){
    const other=structuredClone(doc);change(other);
    assert.throws(()=>replaceLocked(q.stem==="edit"?doc:other,lock,candidate),/变化/);
  }
});

test("cloze and word bank cannot be patched one blank at a time",()=>{
  for(const type of ["cloze","word_bank"]){
    const doc=parse(sample.replace("reading",type));
    const g=doc.sections[0].groups[0];
    if(type==="word_bank")g.word_bank=["blue","red"];
    const lock=lockQuestion(doc,g.questions[0].id);
    assert.ok(lock.whole);
    assert.throws(()=>replaceLocked(doc,lock,parse("1. Why?\n答案：OK")));
    const candidate=structuredClone(doc);
    candidate.sections[0].groups[0].passage_body="New";
    assert.equal(replaceLocked(doc,lock,candidate).sections[0].groups[0].passage_body,"New");
  }
});

test("late response discarded after cancellation, failure resumes at first missing segment",async()=>{
  const job=createJob<number,number>([1,2,3]);
  const c=new AbortController(),statuses:string[]=[];
  await execute(job,async n=>{if(n===2)c.abort();return n},j=>statuses.push(j.status),c.signal);
  assert.deepEqual(statuses.slice(-2),["cancelling","cancelled"]);
  assert.deepEqual(job.results,[1]);
  const signal=new AbortController().signal;
  await execute(job,async()=>{throw Error("bad")},()=>{},signal);
  assert.equal(job.status,"partial");
  const calls:number[]=[];
  await execute(job,async n=>{calls.push(n);return n},()=>{},signal);
  assert.deepEqual(calls,[2,3]);
  assert.equal(job.status,"success");
  const empty=createJob([1]);
  await execute(empty,async()=>{throw Error("bad")},()=>{},signal);
  assert.equal(empty.status,"failed");
});

test("locked plan, strict points, global numbering and whole-paper checks",()=>{
  const sections=["a","b"].map(id=>({id,type:"general",groups:[{id,count:2,points:3}]}));
  const job=planPaper({subject:"math",requirement:"计算",version:1,id:"p",revision:1,sections});
  sections[0].groups[0].points=5;
  assert.equal(job.spec.sections[0].groups[0].points,3);
  assert.ok(unitPrompt(job,true).length>100);
  const chunk="标题：卷\n大题：计算|general|3\n1. 😀计算\n答案：1\n2. 答案是2\n答案：2";
  assert.throws(()=>checkUnit(job,chunk.replace("|3","|2")));
  assert.throws(()=>checkUnit(job,chunk+"\n试卷结束\n3. 意外多出的题目"));
  job.results.push(checkUnit(job,chunk+"\n试卷结束\n提示：请复制试题到 TutorOS Paper 即可。"));
  assert.throws(()=>assemble(job));
  job.results.push(checkUnit(job,chunk));
  const result=parsePasteTextOffline(assemble(job));
  assert.deepEqual(result.summary.original_numbers,[1,2,3,4]);
  assert.equal(computeNumbering(result.draft).totalScore,12);
  assert.match(reviewPaper(result.draft,job),/重复/);
  assert.match(reviewPaper(result.draft,job),/泄答/);
});

test("overlay is isolated per image occurrence, audience, asset and caption edit",()=>{
  const layer=emptyLayer("a");
  layer.facts="private";layer.marks=[{x:15,y:30,text:"secret",audience:"teacher"}];
  const m={type:"image" as const,asset_id:"a",alt:withCaption(encodeLayer("title",layer),"updated")};
  assert.deepEqual(readLayer(m),layer);
  assert.deepEqual(filterMediaForAudience([m],"student"),[{...m,alt:"updated"}]);
  assert.doesNotMatch(JSON.stringify(filterMediaForAudience([m],"teacher")),/private/);
  assert.match(JSON.stringify(filterMediaForAudience([m],"teacher")),/secret/);
  assert.deepEqual(readLayer({...m,asset_id:"b"}),emptyLayer("b"));
});

test("encodeLayer omits suffix for empty layers and clears old suffix on image replacement",()=>{
  const empty=emptyLayer("a");
  assert.equal(encodeLayer("题图",empty),"题图");
  assert.equal(encodeLayer("题图",{...empty,facts:"   \t\n "}),"题图");
  assert.doesNotMatch(encodeLayer("题图",empty),/@paper-figure-v1:/);

  const editedVariants=[
    {...empty,crop:[10,0,0,0]},
    {...empty,gray:true},
    {...empty,marks:[{x:20,y:40,text:"A",audience:"both" as const}]},
    {...empty,facts:"{\"kind\":\"triangle\"}"},
  ];
  for(const layer of editedVariants){
    const encoded=encodeLayer("题图",layer);
    assert.match(encoded,/\n@paper-figure-v1:/);
    assert.deepEqual(readLayer({type:"image",asset_id:"a",alt:encoded}),layer);
  }

  const withEdits=encodeLayer("旧图",{...empty,gray:true,facts:"secret-note",marks:[{x:50,y:50,text:"旧标注",audience:"teacher"}]});
  assert.match(withEdits,/@paper-figure-v1:/);
  const replaced=encodeLayer(withEdits,emptyLayer("b"));
  assert.equal(replaced,"旧图");
  assert.doesNotMatch(replaced,/@paper-figure-v1:/);
  assert.doesNotMatch(replaced,/secret-note|旧标注/);
  assert.deepEqual(readLayer({type:"image",asset_id:"b",alt:replaced}),emptyLayer("b"));
});
