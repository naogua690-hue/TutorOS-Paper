import {renderApiPrompt,renderExternalPrompt,resolveMethods,summarizePaperSpec,type PaperSpec} from "../authoring/index.ts";
import {createJob,type Job} from "./jobs.ts";

type Unit={index:number;title:string;count:number;points:number};
export type PaperJob=Job<Unit,string> & {spec:PaperSpec;id:string;vocabularyRetryUsed?:boolean};

export function planPaper(input:PaperSpec):PaperJob {
  const spec=structuredClone(input);
  const summary=summarizePaperSpec(spec);
  if (!summary.isCompleteSpec || summary.targetTotalConflict) throw Error(summary.targetTotalConflict || "请先确定题数和分值。");
  const units=summary.sections.map((s,index)=>({index,title:s.title,count:s.count!,points:s.points!}));
  return {...createJob<Unit,string>(units),spec,id:crypto.randomUUID()};
}

// English units need topic cues and vocabulary, not every earlier explanation.
function englishSummary(results: string[], vocabulary: boolean) {
  const words = new Set<string>();
  const topics: string[] = [];
  for (const raw of results) {
    for (const block of raw.matchAll(/^材料[:：]([\s\S]*?)(?=^材料结束|^\d+[.．、]\s|(?![\s\S]))/gm)) {
      const terms = (block[1].toLowerCase().match(/[a-z]{3,}/g) ?? [])
        .filter(w => !/^(the|and|not|you|her|him|his|she|our|for|but|are|was|has|had|did|can|how|who|its|all|out|too|this|that|with|from|they|have|were|will|what|when|their|there|then|some|about|would|your|them|into|which|could|after|also)$/.test(w));
      if (terms.length) topics.push([...new Set(terms)].slice(0, 6).join(" "));
      if (vocabulary) for (const word of terms) words.add(word);
    }
    if (vocabulary) for (const m of raw.matchAll(/^(?:参考)?答案[:：]\s*([a-z]{3,})[ \t]*$/gim)) words.add(m[1].toLowerCase());
  }
  const cues = [...new Set([...topics.join(" ").split(" "), ...words])].filter(Boolean);
  return cues.length ? (vocabulary ? "前文可见词，独立拼写避开同根词，已给词库允许复用：" : "前文主题线索，允许复用常用词：") + cues.slice(0, vocabulary ? 500 : 55).join(" ") : "";
}

export function extractPriorSummary(results: string[], english = false, vocabulary = false): string {
  if (english) return englishSummary(results, vocabulary);
  const sections = results.map(raw => {
    const passages: Set<string>[] = [new Set()];
    let topics = passages[0];
    const items: string[] = [];
    let stem = "", answer = "", concept = "";
    const options = new Map<string, string>();
    function flush() {
      const key = answer.replace(/[.。]$/, "");
      const value = options.get(key) || answer;
      const task = stem.replace(/[（(]\d+[)）]\s*_+/g, "").trim();
      if (task || value) items.push([task.slice(0, 105), concept, value && "答:" + value.slice(0, 100)].filter(Boolean).join(" "));
      options.clear();
      stem = answer = concept = "";
    }
    for (const line of raw.split(/\r?\n/).map(l => l.trim())) {
      if (/^材料[:：]/.test(line)) {
        flush();
        topics = new Set();
        passages.push(topics);
      }
      const question = /^\d{1,3}\s*[.．、]\s*(.+)$/.exec(line);
      if (question) { flush(); stem = question[1]; continue; }
      const field = /^(参考答案|答案|解析|考点)[:：]\s*(.*)/.exec(line);
      if (field) {
        if (field[1].includes("答案")) answer = field[2];
        else concept = field[2].slice(0, 38);
      } else if (/^[A-H][.．、)）]/.test(line)) {
        for (const m of line.matchAll(/(?:^|\s)([A-H])[.．、)）]\s*(.*?)(?=\s+[A-H][.．、)）]|$)/g)) options.set(m[1], m[2]);
      } else if (line && !/^(组结束|材料结束|评分[:：])/.test(line)) {
        for (const word of line.match(/[A-Za-z]{4,}|[\u4e00-\u9fff]{2,10}|\d+(?:[.+*/=<>-]\d+)*/g) ?? []) {
          if (!/^(the|and|not|you|her|him|his|she|our|for|but|are|was|has|had|did|can|how|who|its|all|out|too|this|that|with|from|they|have|were|材料)$/i.test(word)) topics.add(word);
        }
      }
    }
    flush();
    const keywords = passages.filter(p => p.size).map(p => "材料关键词：" + [...p].slice(0, 32).join(" "));
    return [...keywords, ...items].filter(Boolean).join("\n");
  });
  return sections.some(Boolean) ? "\n避免重复题干、相同数值关系及泄答：\n" + sections.join("\n") : "";
}

export function unitPrompt(job:PaperJob,external=false) {
  const {index,points}=job.plan[job.results.length];
  const priorNote = job.results.length > 0 ? extractPriorSummary(job.results, job.spec.subject === "english", ["word_bank", "fill", "spelling", "vocabulary"].includes(job.spec.sections[index].type)) : "";
  const spec = {...job.spec, fullSectionCount:job.spec.sections.length, sections:[job.spec.sections[index]], targetTotal:points};
  const render = external ? renderExternalPrompt : renderApiPrompt;
  return render(spec, summarizePaperSpec(spec), resolveMethods(spec), {index, total:job.plan.length, prior:priorNote});
}
