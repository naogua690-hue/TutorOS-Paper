import { generateEntityId } from "./document.ts";
import { computeNumbering, resolveQuestionScore } from "./numbering.ts";
import type { PaperDocument, CheckIssue } from "./types.ts";
import { SUBJECT_OPTIONS, gradeFromTitle, stripLeadingSectionNumeral } from "./constants.ts";
import { defaultQtype, normalizeSectionType } from "./parser.ts";

const headingPattern = /^([^（）()，,。:：]{1,24}?)\s*[（(]?\s*每(?:小)?题\s*(\d+(?:\.\d+)?)\s*分\s*[）)]?$/;
const standaloneScorePattern = /^[（(]?\s*每(?:小)?题\s*(\d+(?:\.\d+)?)\s*分\s*[）)]?[。；;]?$/;

export function importHint(doc: PaperDocument, index: number) {
  const block = doc.unparsed_blocks[index];
  const text = block.raw.trim();
  const source = doc.sources.find(s => s.id === block.span.source_id);
  if (!source || !text || /[\r\n]/.test(text)) return;
  const stripped = stripLeadingSectionNumeral(text);
  const heading = stripped.match(headingPattern);
  const standalone = heading ? null : stripped.match(standaloneScorePattern);
  if (!heading && !standalone) {
    if (!source.raw_source.trimStart().startsWith(text) || block.after_id || text.length > 64 ||
        !/试卷|练习|检测|测试|小测|考试|作业|测验|复习|周测|月考|[卷题]$/.test(text) ||
        /每题|分[）)]?$|^[一二三四五六七八九十]+、/.test(text)) return;
    return { kind: "title" as const, label: "用作卷名", apply() {
      const meta = { ...doc.meta, title: text };
      const grade = gradeFromTitle(text);
      if (!meta.grade && grade) meta.grade = grade;
      if (meta.subject_id === "general")
        meta.subject_id = SUBJECT_OPTIONS.find(o => text.includes(o.label))?.value ?? "general";
      return { ...doc, meta, unparsed_blocks: doc.unparsed_blocks.filter(b => b !== block) };
    }};
  }
  const title = heading ? heading[1].trim() : "";
  const score = Number((heading ?? standalone)![heading ? 2 : 1]);
  if (!Number.isFinite(score) || score <= 0) return;
  const [type, known] = heading ? normalizeSectionType(title, title) : ["general", true] as const;
  if (!known) return;
  // A shared passage is indivisible. Never apply a heading to later sections or another paste.
  const follows = (span?: typeof block.span) => span && span.source_id === block.span.source_id && span.start >= block.span.end;
  const section = doc.sections.find(s => s.groups.some(g => follows(g.questions[0]?.span)));
  if (!section || section.section_type !== "general" || section.score_each != null ||
      section.title !== "普通题组" || !follows(section.groups[0]?.questions[0]?.span)) return;
  if (doc.unparsed_blocks.some(b => b !== block && b.span.source_id === block.span.source_id &&
      /每(?:小)?题|^[一二三四五六七八九十]+、/.test(b.raw.trim()))) return;
  if (standalone) {
    return { kind: "heading" as const, label: "每题设为 " + score + " 分", apply() {
      return {
        ...doc, unparsed_blocks: doc.unparsed_blocks.filter(b => b !== block),
        sections: doc.sections.map(s => s !== section ? s : { ...s, score_each: score }),
      };
    }};
  }
  return { kind: "heading" as const, label: "设为" + title + "，每题 " + score + " 分", apply() {
    return {
      ...doc, unparsed_blocks: doc.unparsed_blocks.filter(b => b !== block),
      sections: doc.sections.map(s => s !== section ? s : {
        ...s, title, section_type: type, score_each: score,
        groups: s.groups.map(g => ({ ...g, questions: g.questions.map(q => ({
          ...q, qtype: defaultQtype(type, q.options.length > 0),
        })) })),
      }),
    };
  }};
}

export function removeBlockIssue(issues: CheckIssue[], index: number, before: PaperDocument, after: PaperDocument) {
  const resolved = issues.filter(issue => issue.code === "unparsed_block")[index];
  const scored = new Set<string>();
  for (const [i, section] of after.sections.entries()) {
    if (!section.score_each || section.score_each === before.sections[i]?.score_each) continue;
    scored.add(section.id);
    for (const group of section.groups) for (const q of group.questions) {
      if (resolveQuestionScore(q, section) > 0) scored.add(q.id);
    }
  }
  let blockIndex = 0;
  return issues.filter(issue => {
    if (issue === resolved) return false;
    // The backend shares score_check between missing marks and conflicting subpart totals.
    const missing = issue.code === "missing_score" ||
      (issue.code === "score_check" && issue.message.includes("缺少分值"));
    return !(missing && issue.level === "warning" && scored.has(issue.entity_id));
  }).map(issue => {
    if (issue.code !== "unparsed_block") return issue;
    const id = "unparsed_" + blockIndex++;
    return /^unparsed_\d+$/.test(issue.entity_id) ? { ...issue, entity_id: id } : issue;
  });
}

export function appendPaper(base:PaperDocument, incoming:PaperDocument, checks:CheckIssue[]){
  const part=structuredClone(incoming)
  const ids=new Map<string,string>()
  function rename(item:{id:string},prefix:string){
    const id=generateEntityId(prefix)
    ids.set(item.id,id)
    item.id=id
  }
  for(const s of part.sources)rename(s,"src")
  for(const s of part.sections){
    rename(s,"sec")
    for(const g of s.groups){
      rename(g,"grp")
      for(const q of g.questions){
        rename(q,"q")
        if(q.span)q.span.source_id=ids.get(q.span.source_id)??q.span.source_id
        for(const sub of q.subparts)rename(sub,"part")
      }
    }
  }
  for(const [i,b] of part.unparsed_blocks.entries()){
    ids.set("unparsed_"+i,"unparsed_"+(base.unparsed_blocks.length+i))
    b.span.source_id=ids.get(b.span.source_id)??b.span.source_id
    if(b.after_id)b.after_id=ids.get(b.after_id)??null
  }
  const offset=computeNumbering(base).questionCount
  const appendedIssues=checks.map(issue=>{
    const n=issue.question_no ? issue.question_no+offset : undefined
    return {...issue,entity_id:ids.get(issue.entity_id)??issue.entity_id,
      group_id:issue.group_id ? ids.get(issue.group_id)??issue.group_id : undefined,
      question_no:n,message:n ? issue.message.replace(/^第\s*\d+\s*题/,"第 "+n+" 题") : issue.message}
  })
  return {issues:appendedIssues,doc:{...base,sources:base.sources.concat(part.sources),sections:base.sections.concat(part.sections),
    unparsed_blocks:base.unparsed_blocks.concat(part.unparsed_blocks)}}
}
