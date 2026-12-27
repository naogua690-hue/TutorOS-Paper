import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";
import {buildAuthoringBundle} from "../src/authoring/index.ts";
import {planPaper, unitPrompt} from "../src/generation/planner.ts";
import {priorEnglishPassages} from "../src/generation/assembler.ts";
import {requestUnit} from "../src/generation/executor.ts";

test("seven compact English units keep teaching constraints in both channels",()=>{
  const {spec}=buildAuthoringBundle({subjectId:"english",grade:"七年级下册",region:"浙江温州",
    requirement:"温州七年级下册英语期末模拟卷，满分100分，考试时间90分钟",mode:"综合试卷"});
  const job=planPaper(spec);
  assert.equal(job.plan.length,7);
  let total=0;
  for (const unit of job.plan) {
    total+=unitPrompt(job).length;
    for(const external of [false,true]){
      const p=unitPrompt(job,external);
      for(const rule of ["七年级","100分","学段边界","独立场景","同根词","逐项说明错误选项的排除依据"]) assert.ok(p.includes(rule),rule);
      if(unit.index) assert.match(p,/library/);
      if(unit.title.includes("阅读理解")) assert.match(p,/160–220/);
      if(unit.title.includes("完形")) assert.match(p,/语境线索.*唯一答案/);
      if(unit.title.includes("书面表达")) assert.match(p,/100% 写进学生题干/);
      assert.doesNotMatch(p,/长解析/);
    }
    job.results.push("材料：Library books and gifts\n材料结束\n"+("1. Who?\n答案：A\n解析：长解析\n").repeat(15));
  }
  assert.ok(total<22000,String(total));
});

test("local leak verdict permits one paid redraw per job and preserves rejected draft",async t=>{
  const requests:any[]=[];
  let budget=1;
  let draft="";
  const reserve=()=>budget-- > 0;
  t.mock.method(globalThis,"fetch",async (_url:string, init:RequestInit)=>{
    requests.push(JSON.parse(String(init.body)));
    return Response.json({text:"draft"+requests.length,vocabulary_leaks:["gift","gifts"]});
  });
  const run=()=>requestUnit("本段","english",new AbortController().signal,"A gift",reserve,text=>draft=text);
  await assert.rejects(run(),/重出后/);
  assert.equal(requests.length,2);
  assert.equal(draft,"draft2");
  assert.equal(requests[0].prompt,"本段");
  assert.equal(requests[1].limits.priorPassages,"A gift");
  assert.match(requests[1].prompt,/gift, gifts/);
  await assert.rejects(run(),/前文重复/);
  assert.equal(requests.length,3);
});

test("successful redraw accepts only the replacement",async t=>{
  let calls=0;
  t.mock.method(globalThis,"fetch",async ()=>Response.json(++calls===1?
    {text:"bad",vocabulary_leaks:["gift"]}:{text:"clean"}));
  assert.equal(await requestUnit("本段","english",new AbortController().signal,"gift",()=>true),"clean");
  assert.equal(calls,2);
});

test("replay archived G7B units",{skip:!process.env.PAPER_PROBE_C},()=>{
  const read=(name:string)=>readFileSync(process.env.PAPER_PROBE_C+"/"+name,"utf8");
  const job=planPaper(JSON.parse(read("paper_spec.json")).spec);
  let total=0;
  for(const raw of read("assembled_paste.txt").split(/^大题：/m).slice(1)){
    const prior=priorEnglishPassages(job);
    if([3,4].includes(job.results.length)) {
      for(const term of ["buy","really","put","cooked","laughed"]) {
        assert.ok(prior.includes(term),term);
        assert.ok(unitPrompt(job).includes(term),term);
      }
      assert.doesNotMatch(prior,/答案：/);
    } else assert.equal(prior,"");
    total+=unitPrompt(job).length;
    job.results.push("大题："+raw);
  }
  assert.equal(job.results.length,7);
  assert.ok(total<22150,String(total));
});
