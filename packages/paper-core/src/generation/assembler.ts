import {computeNumbering,knownQuestionScore} from "../numbering.ts";
import {parsePasteTextOffline} from "../parser.ts";
import type {PaperJob} from "./planner.ts";
import type {PaperDocument} from "../types.ts";

function segmentBody(raw:string) {
  const text=raw.trim().replace(/\r\n?/g,"\n");
  const end=/^\s*试卷结束[ \t]*$/m.exec(text);
  if(!end) return text;
  const tail=text.slice(end.index+end[0].length).trim();
  if(tail && !/^提示[:：]请复制[^\n]*TutorOS Paper[^\n]*$/i.test(tail))
    throw Error("试卷结束后还有内容，请核对本段原文。");
  return text.slice(0,end.index).trimEnd();
}

// Only local validation needs the full passages. Never append these to the LLM prompt.
export function priorEnglishPassages(job: PaperJob): string {
  if (job.spec.subject !== "english" ||
      !["word_bank", "fill", "spelling", "vocabulary"].includes(job.spec.sections[job.results.length].type)) return "";
  return job.results.flatMap((text, i) => {
    if (!["reading", "task_reading", "cloze"].includes(job.spec.sections[i].type)) return [];
    const {draft} = parsePasteTextOffline(segmentBody(text), {subject_id: "english"});
    return draft.sections.flatMap(s => s.groups.map(g => g.passage_body));
  }).join("\n");
}

export function checkUnit(job:PaperJob,text:string) {
  const unit=job.plan[job.results.length];
  const {draft}=parsePasteTextOffline(segmentBody(text),{subject_id:job.spec.subject});
  const refs=computeNumbering(draft);
  if (refs.questionCount!==unit.count || draft.unparsed_blocks.length)
    throw Error(unit.title+" 应有 "+unit.count+" 题，识别到 "+refs.questionCount+" 题，请核对原文和分组。");
  const section=job.spec.sections[unit.index];
  if (draft.sections.some(s=>s.section_type!==section.type && s.title!==section.title))
    throw Error("请核对大题名称和题型，当前需要"+unit.title+"。");
  const groups=section.groups;
  const expected=groups.flatMap(g=>g.itemPoints??Array(g.count).fill(g.points));
  if (refs.questions.some((r,i)=>knownQuestionScore(r.question,draft.sections[r.sectionIndex])!==expected[i]))
    throw Error(unit.title+" 分值与蓝图不符，请核对每题分值。");
  const passages=groups.filter(g=>g.hasPassage);
  const actual=draft.sections.flatMap(s=>s.groups).filter(g=>g.passage_body);
  const perQuestionPassages =
    section.type==="short_answer" &&
    passages.length===1 &&
    (passages[0].count??0)>1 &&
    actual.length===passages[0].count &&
    actual.every(g=>g.questions.length===1);
  if (passages.length && !perQuestionPassages && (actual.length!==passages.length || passages.some((g,i)=>g.count!==actual[i].questions.length)))
    throw Error("共享材料数量或组内题数不符，请完整回填。");
  if (passages.some((g,i)=>g.wordBankSize && g.wordBankSize!==actual[i]?.word_bank?.length))
    throw Error("备选词库不完整，请核对词数。");
  return text;
}

function cleanAssembledTitle(text: string): string {
  return text.replace(
    /^(标题\s*[:：]\s*[^\n]*?)(?:[（(][^）)\n]*(?:选择题|填空题|解答题|计算题|阅读理解|完形填空|积累与运用|判断题|部分|卷[一二三123])[^）)\n]*[）)]|[—\-–·•]\s*(?:选择题|填空题|解答题|计算题|阅读理解|完形填空|积累与运用|判断题|部分))\s*$/m,
    "$1",
  );
}

function shiftSegmentBlankMarkers(text: string, offset: number, unitCount: number): string {
  if (offset <= 0 || unitCount <= 0) return text;
  // Only shift when the segment uses 1-based blank markers like (1)____ or ____(1)
  const hasOneBased =
    /[（(]\s*1\s*[）)]\s*_{2,}/.test(text) || /_{2,}\s*[（(]\s*1\s*[）)]/.test(text);
  if (!hasOneBased) return text;
  let out = text.replace(/([（(]\s*)(\d{1,2})(\s*[）)]\s*_{2,})/g, (m, pre, numStr, post) => {
    const k = Number(numStr);
    return k >= 1 && k <= unitCount ? `${pre}${k + offset}${post}` : m;
  });
  out = out.replace(/(_{2,}\s*[（(]\s*)(\d{1,2})(\s*[）)])/g, (m, pre, numStr, post) => {
    const k = Number(numStr);
    return k >= 1 && k <= unitCount ? `${pre}${k + offset}${post}` : m;
  });
  return out;
}

export function assemble(job:PaperJob) {
  if (job.results.length!==job.plan.length) throw Error("请先完成剩余大题。");
  let n=0;
  return job.results.map((raw,i)=>{
    const offset=n;
    const text=segmentBody(raw);
    const body=i?text.replace(/^标题\s*[:：].*\n/,""):cleanAssembledTitle(text);
    // Rewrite only question starts identified by the parser, never numbered passage lines.
    const {draft}=parsePasteTextOffline(body,{subject_id:job.spec.subject});
    const questions=computeNumbering(draft).questions;
    const chars=Array.from(body);
    for (const {question:q} of questions) {
      n++;
      if (!q.span) continue;
      const at=q.span.start;
      const m=chars.slice(at,at+20).join("").match(/^(\s*)(\d+)(?=\s*[.．、)）])/);
      if (m) {
        chars[at+m[1].length]=String(n);
        for(let j=1;j<m[2].length;j++) chars[at+m[1].length+j]="";
      }
    }
    return shiftSegmentBlankMarkers(chars.join(""),offset,questions.length);
  }).join("\n");
}

export function reviewPaper(doc:PaperDocument,job:PaperJob) {
  const refs=computeNumbering(doc);
  const notes:string[]=[];
  const seen=new Map<string,number>();
  if(refs.questionCount!==job.plan.reduce((a,b)=>a+b.count,0)) notes.push("整卷题数与蓝图不符");
  if (Math.abs(refs.totalScore-job.plan.reduce((a,b)=>a+b.points,0))>0.001) notes.push("总分与蓝图不符");
  const passages=doc.sections.map(s=>s.groups.map(g=>g.passage_body).join(" ").toLowerCase());
  for (const {question:q,globalNo:n,sectionIndex} of refs.questions) {
    const answers=q.answers.map(a=>q.options.find(o=>o.key===a)?.text??a);
    if (answers.some(a=>a.trim().length>=4 && passages.some((p,i)=>i!==sectionIndex && p.includes(a.trim().toLowerCase()))))
      notes.push("第 "+n+" 题答案出现在其他大题材料中，请检查泄答");
    const key=[q.stem,...q.options.map(o=>o.text),...q.subparts.map(p=>p.stem)].join("").replace(/\s/g,"").toLowerCase();
    if (key.length>2 && seen.has(key)) notes.push("第 "+seen.get(key)+"、"+n+" 题可能重复");
    seen.set(key,n);
    if (/答案[为是:：]|正确选项[为是]|参考解析|answer\s*[:：]/i.test(key)) notes.push("第 "+n+" 题可能泄答");
  }
  const letters=refs.questions.map(({question:q})=>q.options.length===4?q.answers[0]:"").join(" ");
  if(/([ABCD])(?: \1){3}/.test(letters)) notes.push("连续四道选择题的答案相同，请核对选项分布");
  return notes.join("。") || "已核对总分、重复题干和显式答案提示，请复核内容。";
}
