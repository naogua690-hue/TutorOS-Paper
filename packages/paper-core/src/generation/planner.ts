import {renderApiPrompt,renderExternalPrompt,resolveMethods,summarizePaperSpec,type PaperSpec} from "../authoring/index.ts";
import {createJob,type Job} from "./jobs.ts";

type Unit={index:number;title:string;count:number;points:number};
export type PaperJob=Job<Unit,string> & {spec:PaperSpec;id:string};

export function planPaper(input:PaperSpec):PaperJob {
  const spec=structuredClone(input);
  const summary=summarizePaperSpec(spec);
  if (!summary.isCompleteSpec || summary.targetTotalConflict) throw Error(summary.targetTotalConflict || "请先确定题数和分值。");
  const units=summary.sections.map((s,index)=>({index,title:s.title,count:s.count!,points:s.points!}));
  return {...createJob<Unit,string>(units),spec,id:crypto.randomUUID()};
}

function extractPriorSummary(results: string[]): string {
  const items: string[] = [];
  for (const raw of results) {
    const lines = raw.replace(/\r\n?/g, "\n").split("\n");
    let currentStem = "";
    for (const line of lines) {
      const trimmed = line.trim();
      const qm = /^\d{1,3}\s*[.．、]\s*(.+)$/.exec(trimmed);
      if (qm) {
        if (currentStem) items.push(currentStem);
        currentStem = qm[1].replace(/\s+/g, " ").slice(0, 40);
        continue;
      }
      const am = /^(?:参考答案|答案)\s*[:：]\s*(.+)$/.exec(trimmed);
      if (am && currentStem) {
        currentStem += ` [答:${am[1].trim().slice(0, 20)}]`;
        items.push(currentStem);
        currentStem = "";
      }
    }
    if (currentStem) items.push(currentStem);
  }
  if (!items.length) return "";
  return (
    "\n【已生成前序大题摘要（严禁重复相同题干、相同数值、相同考点或泄露答案）】\n" +
    items.slice(0, 45).map((s, i) => `${i + 1}. ${s}`).join("\n")
  );
}

export function unitPrompt(job:PaperJob,external=false) {
  const {index,points}=job.plan[job.results.length];
  const priorNote = job.results.length > 0 ? extractPriorSummary(job.results) : "";
  const spec={...job.spec,sections:[job.spec.sections[index]],targetTotal:points,
    requirement:job.spec.requirement+priorNote+"\n以上为全卷背景。只生成下列大题，题号从 1 开始，不输出其他大题。"};
  return (external?renderExternalPrompt:renderApiPrompt)(spec,summarizePaperSpec(spec),resolveMethods(spec));
}
