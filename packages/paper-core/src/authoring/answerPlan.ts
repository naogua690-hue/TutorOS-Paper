import type { PaperDocument } from "../types.ts";

type PlanRow = { first: number; last: number; blanks: number; words: number; cue: boolean };

function count(text?: string): number {
  if (!text) return 0;
  return /^\d+$/.test(text) ? Number(text) : "零一二三四五六七八九十".indexOf(text.replace("两","二"));
}

// Separate the teacher's three independent quantities. Never infer a section from an example,
// passage, an unknown total, or a section with no explicit per-item response requirement.
export function answerPlan(req: string): PlanRow[] {
  if (/篇|短文|材料题|任选|例如|比如|[~～至]|(?:不要|取消|去掉|不出).{0,8}道|[0-9][-—–][0-9]|第\d+道|共.{1,4}道.{0,8}其中/.test(req)) return [];
  if (/(?<![共计])(?:\d+|[一二两三四五六七八九十])\s*小?题/.test(req)) return [];
  const heads = [...req.matchAll(/(?<![第\d一二两三四五六七八九十])(\d+|[一二两三四五六七八九十])\s*道/g)];
  if (!heads.length) return [];
  const rows: PlanRow[] = [];
  let first = 1;
  for (let i = 0; i < heads.length; i++) {
    const n = count(heads[i][1]);
    if (!(n > 0 && n <= 100)) return [];
    const clause = req.slice(heads[i].index! + heads[i][0].length,heads[i+1]?.index);
    const explicit = /每(?:小|道)?题(?:有|含|设|留|为)?\s*(\d+|[一二两三四五六七八九十])个?(?:独立)?空/.exec(clause);
    const length = /(?:每空(?:限|只|仅)?(?:填|填入)?|需(?:要)?填(?:入)?)\s*(\d+|[一二两三四五六七八九十])个?(?:单)?词/.exec(clause);
    const words = count(length?.[1]);
    if (words && /选项|选词|词库/.test(clause)) return [];
    const blanks = count(explicit?.[1]) || (words && /单句|单空/.test(clause) ? 1 : 0);
    if (blanks > 1 && length && !length[0].startsWith("每空")) return [];
    if ((explicit && !count(explicit[1])) || (length && !words) || !blanks || blanks > 10 || words > 15 || /多空|至少|至多|不超过|左右|以内|以上|以下/.test(clause)) return [];
    const cue = /括号(?:中|内)?(?:所给)?(?:单)?词|括号.{0,6}提示词/.test(clause) && !/无提示|不给|不带|不要.{0,4}括号/.test(clause);
    rows.push({first,last:first+n-1,blanks,words,cue});
    first += n;
  }
  const total = /(?:共|总计|合计)\s*(\d+|[一二两三四五六七八九十])\s*(?:道|小题|题)/.exec(req);
  return total && count(total[1]) !== first-1 ? [] : rows;
}

export function describePlan(req: string, api: boolean): string[] {
  const rows = answerPlan(req);
  if (!rows.length) return [];
  return ["【逐题作答格式】按下列顺序分大题，先写完整句子，再将每个目标词组整体替换为一条横线。教师原话优先。示意中的 ... 代表保留的上下文，不照抄。",
    ...rows.map(r => {
      const stem = "... " + Array(r.blanks).fill(r.cue ? "______ (原形)" : "______").join(" ... ") + " ...";
      const answer = Array(r.blanks).fill(Array(r.words || 1).fill("word").join(" ")).join(" | ");
      const pattern = api ? JSON.stringify({stem,answer}) : stem + "\n答案：" + answer;
      return "第" + r.first + (r.last === r.first ? "" : "–" + r.last) + "题，每题 " + r.blanks +
        " 个空" + (r.words ? "，每空恰好 " + r.words + " 个词" : "") + (r.cue ? "，每条横线后用括号给出对应英文原形" : "") + "。格式 " + pattern;
    }),
    "逐题数横线和答案项，二者必须一致。词组整段挖去，禁用相邻的两条横线代替一空。把答案逐空代回检查。客观填空不另附评分细则。"];
}

export function checkAnswerPlan(doc: PaperDocument, req: string): string {
  const rows = answerPlan(req);
  if (!rows.length || doc.meta.subject_id !== "english") return "";
  const qs = doc.sections.flatMap(s=>s.groups.flatMap(g=>g.questions));
  const total = rows[rows.length-1].last;
  if (total !== qs.length) return "按逐题作答要求预计 " + total + " 题，实际 " + qs.length + " 题，请核对。";
  const problems: string[] = [];
  for (const {first,last,blanks,words,cue} of rows) {
    for (let i=first;i<=last;i++) {
      const q = qs[i-1];
      const visible = q.stem.match(/[_＿]{2,}|[（(]\s*[)）]/g)?.length ?? 0;
      const missingCue = cue && (q.stem.match(/[（(]\s*[A-Za-z][A-Za-z'’ -]*[)）]/g)?.length ?? 0) < blanks;
      if (missingCue || visible !== blanks || q.answers.length !== blanks ||
          (words && q.answers.some(a=>a.trim().split(/\s+/).length !== words))) {
        problems.push("第" + i + "题应有" + blanks + "空" + (words ? "，每空" + words + "词" : "") + (missingCue ? "，请核对括号提示词" : ""));
      }
    }
  }
  return problems.length ? "请核对题面和答案。" + problems.join("。") : "";
}
