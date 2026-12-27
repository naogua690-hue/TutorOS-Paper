import type { OptionKey, Question } from "../types.ts";
import { splitOutsideMath } from "./delimiters.ts";
import { COLLAPSED_ANS_ITEM_RE, INLINE_SCORE_PREFIX_RE, INLINE_SCORE_SUFFIX_RE } from "./grammar.ts";

export function extractInlineScore(text: string): { stem: string; points?: number } {
  const s = text.trim();
  if (!s) return { stem: s };
  let m = INLINE_SCORE_PREFIX_RE.exec(s);
  if (m) {
    const val = Number(m[1]);
    if (Number.isFinite(val) && val > 0) {
      const rest = s.slice(m[0].length).trim();
      return { stem: rest || s, points: val };
    }
  }
  m = INLINE_SCORE_SUFFIX_RE.exec(s);
  if (m && !/本题|共/.test(m[0])) {
    const { parts } = splitInlineSubparts(s);
    if (parts.slice(0, -1).some(part => INLINE_SCORE_SUFFIX_RE.test(part))) return { stem: s };
  }
  if (m) {
    const val = Number(m[1]);
    if (Number.isFinite(val) && val > 0) {
      const rest = s.slice(0, m.index).trim();
      return { stem: rest || s, points: val };
    }
  }
  return { stem: s };
}

export function parseCollapsedAnswers(rawVal: string): Array<{ num: number; ans: string }> {
  const parts = splitOutsideMath(rawVal, "|｜;；").map((s) => s.trim()).filter(Boolean);
  if (parts.length < 2) return [];
  const out: Array<{ num: number; ans: string }> = [];
  let lastNum = 0;
  for (const part of parts) {
    const mm = COLLAPSED_ANS_ITEM_RE.exec(part);
    if (mm) {
      const num = Number.parseInt(mm[1], 10);
      lastNum = num;
      out.push({ num, ans: mm[2].trim() });
    } else if (lastNum > 0) {
      lastNum += 1;
      out.push({ num: lastNum, ans: part });
    }
  }
  return out.length >= 2 ? out : [];
}

export const NON_SUBPART_SECTION_TYPES = new Set(["choice", "true_false", "cloze", "grammar", "word_bank", "writing"]);
export const NUM_SUBPART_START_RE = /^[（(]\s*\d{1,2}\s*[）)]/;
export const OPT_NORM_PREFIX_RE = /^\s*[A-H]\s*[.．、:：]\s*/;
export const EMBEDDED_OPT_LINE_RE = /^\s*([A-H])\s*[.．、:：]\s*(.+?)\s*$/;
export const INLINE_OPT_SEQ_RE = /(?:^|(?<=[\s）)？?。：:]))([A-H])\s*[.．、:：]\s*/g;

export function normOptCmp(text: string): string {
  return String(text || "")
    .normalize("NFKC")
    .trim()
    .replace(OPT_NORM_PREFIX_RE, "")
    .replace(/\s+/g, "")
    .toLowerCase();
}

export function extractStemEmbeddedOpts(stem: string): { stem: string; opts: Array<{ key: OptionKey; text: string }> } {
  const raw = String(stem || "").replace(/\r/g, "").trim();
  if (!raw) return { stem: raw, opts: [] };
  const rawLines = raw.split("\n");
  const found: Array<{ key: OptionKey; text: string }> = [];
  let cut = rawLines.length;
  for (let idx = rawLines.length - 1; idx >= 0; idx -= 1) {
    const st = rawLines[idx].trim();
    if (!st) {
      if (found.length) cut = idx;
      continue;
    }
    const mm = EMBEDDED_OPT_LINE_RE.exec(st);
    if (mm) {
      found.push({ key: mm[1] as OptionKey, text: mm[2].trim() });
      cut = idx;
    } else {
      break;
    }
  }
  if (found.length >= 2) {
    found.reverse();
    const expected = found.every((o, k) => o.key === String.fromCharCode(65 + k));
    if (expected) {
      return { stem: rawLines.slice(0, cut).join("\n").trimEnd(), opts: found };
    }
  }
  const matches = [...raw.matchAll(INLINE_OPT_SEQ_RE)];
  if (matches.length >= 3) {
    for (let startI = matches.length - 3; startI >= 0; startI -= 1) {
      if (matches[startI][1] !== "A") continue;
      const seq = [matches[startI]];
      for (let j = startI + 1; j < matches.length; j += 1) {
        if (matches[j][1] === String.fromCharCode(65 + seq.length)) {
          seq.push(matches[j]);
        } else {
          break;
        }
      }
      if (seq.length >= 3) {
        const prefix = raw.slice(0, seq[0].index ?? 0).trimEnd();
        const parsed: Array<{ key: OptionKey; text: string }> = seq.map((mItem, k) => {
          const startPos = (mItem.index ?? 0) + mItem[0].length;
          const endPos = k + 1 < seq.length ? (seq[k + 1].index ?? raw.length) : raw.length;
          return { key: mItem[1] as OptionKey, text: raw.slice(startPos, endPos).trim() };
        });
        if (parsed.every((p) => Boolean(p.text))) {
          return { stem: prefix, opts: parsed };
        }
      }
    }
  }
  return { stem: raw, opts: [] };
}

export function remapChoiceRefs(qObj: Question, mapping: Map<string, OptionKey>): void {
  let changed = false;
  for (const [k, v] of mapping.entries()) {
    if (k !== v) {
      changed = true;
      break;
    }
  }
  if (!changed) return;
  qObj.answers = qObj.answers.map((a) => {
    const s = String(a).trim();
    const up = s.toUpperCase();
    if (mapping.has(up)) return mapping.get(up)!;
    if (up && [...up].every((ch) => mapping.has(ch))) {
      return [...new Set([...up].map((ch) => mapping.get(ch)!))].sort().join("");
    }
    return s;
  });
  if (qObj.explanation) {
    qObj.explanation = qObj.explanation
      .replace(
        /((?:选项|故选|应选|所以选|因此选|本题选|正确答案[是为]|答案[是为]|排除|选择)\s*)([A-H])(?![A-Za-z0-9])/g,
        (_all, p1: string, l: string) => p1 + (mapping.get(l) ?? l),
      )
      .replace(
        /(?<![A-Za-z0-9])([A-H])(\s*(?:项|选项|正确|错误|不符|符合))/g,
        (_all, l: string, p2: string) => (mapping.get(l) ?? l) + p2,
      );
  }
}

export const INLINE_SUBPART_SPLIT_RE = /(?:^|(?<=[\s。：:；;？?！!\n])|(?<=分[）)\]】])|(?<=分\s[）)\]】]))[（(]\s*([1-9]\d?)\s*[）)]\s*/g;

export function splitInlineSubparts(stem: string): { lead: string; parts: string[] } {
  const s = String(stem || "").trim();
  if (!s) return { lead: s, parts: [] };
  const matches = [...s.matchAll(INLINE_SUBPART_SPLIT_RE)];
  if (matches.length < 2) return { lead: s, parts: [] };
  for (let startI = 0; startI < matches.length - 1; startI += 1) {
    if (Number.parseInt(matches[startI][1], 10) !== 1) continue;
    const seq = [matches[startI]];
    for (let j = startI + 1; j < matches.length; j += 1) {
      if (Number.parseInt(matches[j][1], 10) === seq.length + 1) {
        seq.push(matches[j]);
      } else {
        break;
      }
    }
    if (seq.length >= 2) {
      const lead = s.slice(0, seq[0].index ?? 0).trimEnd();
      const partsOut: string[] = [];
      for (let idx = 0; idx < seq.length; idx += 1) {
        const mItem = seq[idx];
        const segStart = (mItem.index ?? 0) + mItem[0].length;
        const segEnd = idx + 1 < seq.length ? (seq[idx + 1].index ?? s.length) : s.length;
        const body = s.slice(segStart, segEnd).trim();
        if (body) partsOut.push(body);
      }
      if (partsOut.length >= 2) return { lead, parts: partsOut };
    }
  }
  return { lead: s, parts: [] };
}
