// Offline only. No provider, credentials, private samples or service are required.
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { createHash } from "node:crypto";
import { buildAuthoringBundle } from "../packages/paper-core/src/authoring/index.ts";
import { planPaper, unitPrompt } from "../packages/paper-core/src/generation/planner.ts";
import { promptRequirement } from "../packages/paper-core/src/prompt.ts";

const out = process.argv[2];
if (out) mkdirSync(out, {recursive:true});
const cases = [
  ["arithmetic","math","四年级上","8道口算和4道竖式，只要基础题，不用配图。","南京"],
  ["quantity","math","四年级上","看图列式，分别用总量线段图和实物分组，不能用统计图。","南京"],
  ["dictation","chinese","三年级","听写词语，沿用原词，不要作文。"],
  ["english-small","english","五年级","出一篇60词的阅读理解，主题是新同学，不要写作。"],
  ["english-junior","english","七年级下册","温州七年级下册英语期末模拟卷，满分100分，考试时间90分钟。","浙江温州"],
  ["math-junior","math","九年级上册","九上数学期末模拟卷，压轴题先核实条件是否可行。","浙江"],
  ["science","zj_science","八年级上","期末综合卷，实验材料给出读数。","浙江"],
  ["social","zj_social","九年级","史料和统计数据要能被学生核对。","浙江"],
  ["chemistry","chemistry","九年级","给出6道配平方程式练习，不用配图。"],
  ["english-senior","english","高二","语法填空，括号给词可填多个词，不要写作。"],
  ["physics","physics","高一","受力分析与实验读数，注意摩擦方向。"],
  ["biology","biology","高二","实验数据分析，要求学生指出依据。"],
  ["history","history","高三","比较两则材料，不用配图。"],
  ["math-senior","math","高二","证明题，分步给分。\n【补充】不得提前标注待证条件。"],
];
const runs = [];
for (const [id,subjectId,grade,requirement,region] of cases) {
  const bundle = buildAuthoringBundle({subjectId,grade,requirement,region,mode:"综合试卷"});
  const {spec,summary} = bundle;
  const emit = (prompt, external, unit) => {
    const key = id + "-" + (external ? "text" : "api") + "-" + (unit ? unit.index + 1 : "full");
    const issues = [];
    if (promptRequirement(prompt).value !== requirement) issues.push("teacher-boundary");
    if (unit && (!prompt.includes("题号从 1 开始") || /全卷连续题号|全卷小题从 1|全卷共 \d+ 小题|等于全卷小题总数/.test(prompt))) issues.push("unit-numbering");
    if (unit && !prompt.includes(unit.title)) issues.push("missing-section");
    if (external && /JSON 输出时|section\.points|JSON 模式 stem/.test(prompt)) issues.push("protocol-mixing");
    if (/不用配图/.test(requirement) && /配图软引导|diagram JSON|可选 kind/.test(prompt)) issues.push("no-diagram");
    if (subjectId === "biology" && /force_diagram|受力图|重力数值/.test(prompt)) issues.push("unrelated-physics");
    if (subjectId === "english" && !id.endsWith("junior") && /160–220|220–320/.test(prompt)) issues.push("grade-leak");
    if (unit && unit.index && !/前文摘要，仅供查重/.test(prompt)) issues.push("prior-scope");
    if (out) writeFileSync(join(out,key+".txt"),prompt);
    runs.push({key, chars:prompt.length, sha256:createHash("sha256").update(prompt).digest("hex"),
      count:unit?.count ?? summary.totalQuestions, points:unit?.points ?? summary.totalPoints, issues});
  };
  emit(bundle.apiPrompt,false);
  emit(bundle.externalPrompt,true);
  if (!summary.isCompleteSpec || summary.targetTotalConflict) continue;
  const job=planPaper(spec);
  for (const unit of job.plan) {
    for (const external of [false,true]) emit(unitPrompt(job,external),external,unit);
    job.results.push("材料：Library project\n材料结束\n1. 阅读资料\n答案：change\n解析：示例");
  }
}
const stats = {cases:cases.length, prompts:runs.length, flagged:runs.filter(r=>r.issues.length).length,
  chars:runs.reduce((n,r)=>n+r.chars,0), apiCallsSimulated:runs.filter(r=>r.key.includes("-api-")).length};
if (out) writeFileSync(join(out,"manifest.json"),JSON.stringify({stats,runs},null,2));
console.log(stats);
for (const row of runs.filter(r=>r.issues.length).slice(0,8)) console.error(row.key,row.issues.join(", "));
if (stats.flagged) process.exitCode=1;
