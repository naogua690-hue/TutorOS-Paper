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

export function unitPrompt(job:PaperJob,external=false) {
  const {index,points}=job.plan[job.results.length];
  const spec={...job.spec,sections:[job.spec.sections[index]],targetTotal:points,
    requirement:job.spec.requirement+"\n以上为全卷背景。只生成下列大题，题号从 1 开始，不输出其他大题。"};
  return (external?renderExternalPrompt:renderApiPrompt)(spec,summarizePaperSpec(spec),resolveMethods(spec));
}
