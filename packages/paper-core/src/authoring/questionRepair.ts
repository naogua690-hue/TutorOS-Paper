import type { CheckIssue, PaperDocument, Question } from "../types.ts";
import { computeNumbering, knownQuestionScore } from "../numbering.ts";
import { coupled, locateQuestion } from "../generation/patches.ts";
import { extractInlineScore } from "../parsing/questions.ts";
import { splitOutsideMath } from "../parsing/delimiters.ts";
import { parsePasteTextOffline } from "../parsing/parser.ts";
import { ANSWER_RE, EXPLANATION_RE, RUBRIC_RE, QUESTION_RE, OPTION_RE } from "../parsing/grammar.ts";
import { subjectChecks } from "./subjectChecks.ts";
import { mergeRepairedQuestion } from "./repair.ts";
import { collectSingleQuestionGateIssues } from "./reconcile.ts";

export type TeacherField = "answers" | "explanation" | "rubric";
type Field = TeacherField | "stem" | "options";
export type RepairMode = "teacher" | "replace";
export const fieldLabels = {answers:"答案", explanation:"解析", rubric:"评分要点", stem:"题干", options:"选项"};

export function independent({section, group, q}: ReturnType<typeof locateQuestion>) {
  return !coupled(section, group) && !group.passage_body.trim() && !group.media.length &&
    !q.media.length && !q.subparts.length && !/reading|阅读/.test(section.section_type);
}

function dependencies(doc: PaperDocument, id: string) {
  const {section, group, q} = locateQuestion(doc, id);
  const {questions, ...material} = group;
  const {groups, ...heading} = section;
  return JSON.stringify([doc.meta.id, doc.meta.subject_id, doc.meta.grade, heading, material, q]);
}

const evidenceCodes = new Set(["control_pair_scope", "control_pair_conflict", "claim_evidence_scope",
  "period_coverage", "choice_reason_mismatch", "equation_solution_set", "rubric_scope_mismatch",
  "rubric_score_mismatch", "rubric_render_conflict", "dangling_figure_ref", "dangling_table_ref",
  "option_conflict", "subpart_score_sum_mismatch"]);

export function repairHints(issues: CheckIssue[], id: string): string[] {
  return issues.filter(i=>i.entity_id===id && (i.level==="error" || evidenceCodes.has(i.code))).map(i=>i.message);
}

const partLabel = /^[（(]\s*(\d{1,2})\s*[）)]\s*/;

// Never merge answers from two different storage locations or guess multi-blank alignment.
export function canEditAnswers(q: Question) {
  if (!q.subparts.length) return true;
  if (q.subparts.some(p=>p.answers.length)) return !q.answers.length && q.subparts.every((p,i)=>{
    const label = partLabel.exec(p.answers[0] ?? "");
    return p.answers.length<=1 && (!label || Number(label[1])===i+1);
  });
  return !q.answers.length || (q.answers.length===q.subparts.length && q.answers.every((a,i)=>{
    const label = partLabel.exec(a);
    return !label || Number(label[1])===i+1;
  }));
}

export function answerLines(q: Question): string[] {
  if (!q.subparts.length || !canEditAnswers(q)) return q.answers;
  return q.subparts.map((p,i)=>"（"+(i+1)+"）"+(q.answers[i]?.replace(partLabel,"") ?? p.answers[0]?.replace(partLabel,"") ?? ""));
}

function applyAnswers(q: Question, lines: string[]) {
  if (!q.subparts.length) { q.answers=lines; return; }
  if (!canEditAnswers(q) || lines.length!==q.subparts.length)
    throw Error("答案项数必须与小问一一对应，原题已保留。");
  const values = lines.map((line,i)=>{
    const label=partLabel.exec(line);
    const value=line.replace(partLabel,"").trim();
    if (!label || Number(label[1])!==i+1 || !value || /(?:^|\n)\s*[（(]\d+[）)]/.test(value))
      throw Error("请按顺序给每项答案加上（1）（2）等小问编号，不要漏问、合并或调换顺序。");
    return value;
  });
  if (q.subparts.some(p=>p.answers.length)) {
    q.subparts.forEach((part,i)=>{
      part.answers=[partLabel.test(part.answers[0] ?? "") ? lines[i] : values[i]];
    });
  } else q.answers=lines;
}

export function beginRepair(doc: PaperDocument, id: string, mode: RepairMode, requested: TeacherField[], issues: CheckIssue[] = []) {
  const target = locateQuestion(doc, id);
  const {q, section, group} = target;
  const points = knownQuestionScore(q, section);
  if (mode === "replace" && (!independent(target) || points === null))
    throw Error("仅支持分值明确、没有共享材料、配图或分问的独立题。");
  const fields: Field[] = mode === "teacher" ? [...new Set(requested)] : ["stem", "answers", "explanation"];
  if (mode==="teacher" && fields.some(k=>k!=="answers" && k!=="explanation" && k!=="rubric"))
    throw Error("只能修改所选教师字段。");
  if (!fields.length) throw Error("请至少选一项要修改的内容。");
  if (mode === "replace") {
    if (q.options.length) fields.push("options");
    if (q.rubric.length || q.qtype === "writing" || section.section_type === "writing") fields.push("rubric");
  }
  if (!canEditAnswers(q) && fields.includes("answers"))
    throw Error("分问答案请在各小问中手动修改。");
  return {id, mode, points, fields, q, section, group, hints: mode==="teacher" ? repairHints(issues,id) : [], no:computeNumbering(doc).questionNoById[id],
    subject:doc.meta.subject_id, grade:doc.meta.grade, baseline:dependencies(doc, id)};
}
export type Repair = ReturnType<typeof beginRepair>;

export function assertCurrent(doc: PaperDocument, task: Repair) {
  if (dependencies(doc, task.id) !== task.baseline)
    throw Error("原题、分值或材料已变化。已保留回复，请按新题重新核对。");
}

// A late result must not replace a newer preview, even when both requests target the same question.
export function repairRequests() {
  let active: AbortController | undefined;
  return {
    start() {
      active?.abort();
      active = new AbortController();
      return active.signal;
    },
    cancel() { active?.abort(); },
    current(signal: AbortSignal) { return signal === active?.signal && !signal.aborted; },
  };
}

export function repairPrompt(task: Repair, note: string, api: boolean) {
  const {mode, no, q, section, group, fields, points} = task;
  const teacher = mode === "teacher";
  const partPrompts = q.subparts.map((s,i)=>"（"+(i+1)+"）"+s.stem+
      (s.points_value == null ? "" : "（"+s.points_value+"分）"));
  const lines = [
    [task.subject,task.grade,section.title,section.section_type,"第"+no+"题",points === null?"分值未设":points+"分"].filter(Boolean).join(" · "),
    teacher ? "仅补改指定教师字段，不改题面、材料、选项和分值。" :
      "只换这一道独立题。保持题型、分值、难度与考点，使用新情境。独立解答新题，不沿用旧答案。",
    api
      ? "仅输出一个顶层 JSON 对象，键名必须且只能为：" + fields.join("、") + "（分别对应" + fields.map(k=>fieldLabels[k]).join("、") + "），不要嵌套 patch 或使用中文键名。"
      : "只返回："+fields.map(k=>fieldLabels[k]).join("、")+"。",
    "先独立核算，确保题面可答。若有多组合理对照、立场或等价解，请在答案中给出可接受条件，不把示例当唯一答案。评分只覆盖设问，分项合计须与题分一致，互斥档次不累加。",
    ...subjectChecks(task.subject, [section.title, section.section_type, q.qtype, q.stem, section.student_direction,
      group.passage_body, ...partPrompts, note].join("\n"), teacher),
    !!task.hints.length && "上次检查提示，仅作核对线索。请依据当前题面重新验证，不照抄提示。\n"+task.hints.join("\n"),
    q.subparts.length > 0 && "按小问顺序核对答案及分值，不合并小问。",
    q.subparts.length > 0 && fields.includes("answers") &&
      "共"+q.subparts.length+"问，每项以（1）（2）等对应编号开头，每问内部的不同情况用①②等标示。"+
      (api ? "answers 数组每问一个字符串。" : "答案只写一行，各问用 | 分隔。"),
    teacher && "只在指定字段内落实复核结果。若现有条件不足，说明缺少的条件，禁止补造数据。",
    section.student_direction, group.passage_body,
    ...(group.word_bank ?? []), ...(group.task_options ?? []),
    ...[...group.media,...q.media].map(m=>m.type==="table"?m.rows.map(r=>r.join(" | ")).join("\n"):"图片未发送，请勿推测图中数据。"),
    "原题："+q.stem, ...q.options.map(o=>o.key+". "+o.text), ...partPrompts,
    ...(teacher ? ["原教师内容："+JSON.stringify({answers:answerLines(q), explanation:q.explanation, rubric:q.rubric})] : []),
    note.trim() && "教师要求："+note.trim(),
  ];
  if (!api) lines.push(
    "直接返回纯文本，不加开场白、代码围栏、大题标题或分值字段。",
    teacher ? "不要重复题干、题号或选项。" : "用“1. 新题干”开头，保留选项数量与标号，选项各一行。",
    "以下标签各出现一次、独立起行，多空用 | 分隔，评分每项一行，范文可换行：",
    ...fields.filter(k=>k!=="stem" && k!=="options").map(k=>fieldLabels[k]+"：")
  );
  return lines.filter(Boolean).join("\n");
}

function teacherText(text: string) {
  const chunks = new Map<TeacherField,string[]>();
  let current: TeacherField | undefined;
  for (const line of text.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)) {
    const key = ANSWER_RE.test(line) ? "answers" : RUBRIC_RE.test(line) ? "rubric" :
      EXPLANATION_RE.test(line) ? "explanation" : undefined;
    if (key) {
      if (chunks.has(key) && !(key==="answers" && !chunks.get(key)?.length && /^(参考)?范文/.test(line)))
        throw Error("有重复的"+fieldLabels[key]+"，请只保留一份。");
      current = key;
      const value = line.replace(/^[^:：]+[:：]\s*/, "");
      chunks.set(key, value ? [value] : []);
    } else {
      if (!current || /^(?:大题|题干|分值|题分|材料|选项|题号|题型|总分)\s*[:：]|^材料结束|^组结束/.test(line) ||
          OPTION_RE.test(line) || (current !== "rubric" && QUESTION_RE.test(line)))
        throw Error("请只粘贴所选教师字段，不要包含题面、分值或其他题目。");
      chunks.get(current)!.push(line);
    }
  }
  return Object.fromEntries([...chunks].map(([k,v])=>[k,
    k==="rubric" ? v.flatMap(line=>splitOutsideMath(line,"|；;")) : k==="answers" ? splitOutsideMath(v.join("\n"),"|",true) : v.join("\n")]));
}

export function parseRepairText(task: Repair, raw: string): unknown {
  const text = raw.trim().replace(/^```(?:text|plaintext)?\s*\n([\s\S]*?)\n```$/i,"$1");
  if (task.mode === "teacher") return teacherText(text);
  // Accept a legacy single-question wrapper, but never use its title or numbering as the target.
  const wrapped = /^大题\s*[:：]/.test(text);
  if ((!wrapped && !QUESTION_RE.test(text.split(/\r?\n/)[0])) || /^(材料|题型|标题)\s*[:：]/m.test(text))
    throw Error("换题请用“1. 新题干”开头，只粘贴一道独立题。");
  const source = wrapped ? text : "大题：单题 | "+task.section.section_type+" | "+task.points+"\n"+text;
  const {draft} = parsePasteTextOffline(source,
    {subject_id:task.subject});
  const groups = draft.sections.flatMap(s=>s.groups);
  const q = groups[0]?.questions[0];
  if (!q || draft.sections.length!==1 || draft.unparsed_blocks.some(b=>b.raw.trim()!=="组结束") ||
      groups.length !== 1 || groups[0].questions.length !== 1 || groups[0].word_bank?.length || groups[0].task_options?.length ||
      groups[0].passage_body || groups[0].media.length || q.subparts.length || q.media.length)
    throw Error("只接受一道独立题，请核对题数、分问和未识别的内容。");
  const proposed = knownQuestionScore(q, draft.sections[0]);
  if (proposed !== null && proposed !== task.points)
    throw Error("原题为 "+task.points+" 分，候选为 "+proposed+" 分。");
  if (q.options.some((o,i)=>o.key !== task.q.options[i]?.key))
    throw Error("候选选项编号或顺序与原题不一致。");
  return {stem:q.stem, answers:q.answers, explanation:q.explanation,
    ...(q.options.length ? {options:q.options.map(o=>o.text)} : {}),
    ...(q.rubric.length ? {rubric:q.rubric} : {})};
}

export function applyRepair(doc: PaperDocument, task: Repair, patch: unknown) {
  assertCurrent(doc,task);
  if (!patch || typeof patch!=="object" || Array.isArray(patch)) throw Error("未收到有效候选。");
  const input = patch as Record<string, unknown>;
  const unexpected = Object.keys(input).filter(k=>!task.fields.some(f=>f===k));
  if (unexpected.length) throw Error("回复含未请求的字段："+unexpected.join("、"));
  const candidate: Question = structuredClone(task.q);
  for (const key of task.fields) {
    const value = input[key];
    const missing = "请补齐"+fieldLabels[key]+"。";
    if (key==="stem" || key==="explanation") {
      if (typeof value !== "string" || !value.trim()) throw Error(missing);
      candidate[key] = value.trim();
    } else {
      if (!Array.isArray(value) || !value.length || value.some(x=>typeof x!=="string" || !x.trim())) throw Error(missing);
      const lines: string[] = value.map(s=>s.trim());
      if (key==="options") {
        if (lines.length !== task.q.options.length || new Set(lines).size!==lines.length)
          throw Error("请核对选项数量和重复选项。");
        candidate.options = task.q.options.map((o,i)=>({...o,text:lines[i]}));
      } else if (key==="answers") applyAnswers(candidate,lines);
      else candidate[key] = lines;
    }
  }
  if (task.mode==="replace") {
    for (const line of candidate.stem.split(/\r?\n/)) {
      const {points}=extractInlineScore(line);
      if (points !== undefined && points !== task.points) throw Error("候选题干含与原分不一致的分值。");
      if (/^(?:分值|题分|答案|解析|评分要点|大题|材料)\s*[:：]/.test(line.trim()))
        throw Error("请将分值或教师内容移出题干。");
    }
    if (candidate.stem === task.q.stem.trim()) throw Error("题干没有变化，请提供新题。");
    delete candidate.span;
  }
  if (candidate.options.length && task.fields.includes("answers")) {
    for (const answer of candidate.answers) {
      if (/^[A-H]+$/i.test(answer) && [...answer.toUpperCase()].some(k=>!candidate.options.some(o=>o.key===k)))
        throw Error("答案引用了不存在的选项。");
    }
  }
  const merged = mergeRepairedQuestion(doc,task.id,candidate);
  if (!merged.ok) throw Error(merged.errors.join(" "));
  const prior = new Set(collectSingleQuestionGateIssues(doc).issues.map(i=>i.id));
  const added = collectSingleQuestionGateIssues(merged.doc).issues.find(i=>!prior.has(i.id));
  if (added) throw Error(added.message);
  return {doc:merged.doc, candidate};
}
