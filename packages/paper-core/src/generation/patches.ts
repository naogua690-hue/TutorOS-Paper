import type {PaperDocument, QuestionGroup, PaperSection} from "../types.ts";
import {knownQuestionScore} from "../numbering.ts";

export function locateQuestion(doc:PaperDocument,id:string) {
  const hits=doc.sections.flatMap(section=>section.groups.flatMap(group=>
    group.questions.filter(q=>q.id===id).map(q=>({section,group,q}))));
  if (hits.length!==1) throw Error("无法唯一定位原题。");
  return hits[0];
}

export function coupled(section:PaperSection,g:QuestionGroup) {
  return !!(g.word_bank?.length || g.task_options?.length ||
    /cloze|word_bank|完形|选词|词库|七选五/i.test(section.section_type+section.title));
}

export function lockQuestion(doc:PaperDocument,id:string) {
  const {section,group,q}=locateQuestion(doc,id);
  const whole=coupled(section,group);
  const targets=whole?group.questions:[q];
  const prompt=[
    whole?"整体替换这一组，给出完整新材料、词库或任务选项，保持题数。":"仅替换一道题。共享材料固定，不得改动，也不要重复输出材料。",
    "保持题型与各题分值，题干须有新内容。含参考答案与解析。",
    "题型："+section.section_type+" "+section.title,
    "原材料："+group.passage_body,
    "词库与选项："+[...group.word_bank??[],...group.task_options??[]].join(" "),
    ...targets.map((t,i)=>[i+1+".",t.stem,...t.options.map(o=>o.text),...t.subparts.map(p=>p.stem),
      "分值",knownQuestionScore(t,section)??"未定"].join(" "))
  ].join("\n");
  return {id,version:JSON.stringify(doc),whole,prompt};
}

export function replaceLocked(doc:PaperDocument, lock:ReturnType<typeof lockQuestion>, candidate:PaperDocument) {
  if (JSON.stringify(doc)!==lock.version) throw Error("试卷已变化，请重新换题。");
  const next=structuredClone(doc);
  const {section,group,q}=locateQuestion(next,lock.id);
  const incoming=candidate.sections.flatMap(s=>s.groups);
  const g=incoming[0];
  const targets=lock.whole?group.questions:[q];
  if (candidate.unparsed_blocks.length || incoming.length!==1 || g.questions.length!==targets.length)
    throw Error("请核对候选题数和分组，移除未识别内容。");
  if (!lock.whole && ((g.passage_body && g.passage_body!==group.passage_body) ||
      g.word_bank?.length || g.task_options?.length || g.media.length))
    throw Error("共享材料已锁定，请只回填小题。");
  if (lock.whole) {
    if ((group.passage_body && !g.passage_body) || (group.word_bank?.length && group.word_bank.length!==g.word_bank?.length) ||
        (group.task_options?.length && group.task_options.length!==g.task_options?.length) || (group.media.length && !g.media.length))
      throw Error("请带上完整材料、配图和选项再换组。");
    group.passage_body=g.passage_body;
    group.media=structuredClone(g.media);
    if (g.word_bank) group.word_bank=[...g.word_bank];
    if (g.task_options) group.task_options=[...g.task_options];
  }
  const sources=new Map(candidate.sources.map(s=>[s.id,crypto.randomUUID()]));
  next.sources.push(...candidate.sources.map(s=>({...s,id:sources.get(s.id)!})));
  targets.forEach((old,i)=>{
    const item=structuredClone(g.questions[i]);
    if (!item.stem.trim() || (!item.answers.some(Boolean) &&
      !(item.subparts.length && item.subparts.every(p=>p.answers.some(Boolean))))) throw Error("请补齐候选题干和答案。");
    if (old.options.length && old.options.length!==item.options.length) throw Error("请补齐候选选项。");
    if (old.subparts.length && old.subparts.length!==item.subparts.length) throw Error("请保留完整分问。");
    item.id=old.id;
    item.qtype=old.qtype;
    if (old.answer_lines!==undefined) item.answer_lines=old.answer_lines;
    item.subparts.forEach(p=>p.id=crypto.randomUUID());
    if (item.span) item.span.source_id=sources.get(item.span.source_id)!;
    const points=knownQuestionScore(old,section);
    if (points!==null) item.points_value=points;
    group.questions[group.questions.indexOf(old)]=item;
  });
  return next;
}
