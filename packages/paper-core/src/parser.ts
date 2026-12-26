import {
  gradeFromTitle,
  isBinaryTfOptions,
  mapTfAnswerFromOptions,
} from "./constants.ts";
import { sourceOffsets } from "./sourceOffsets.ts";
import { extractDurationMinutes } from "./paperDisplay.ts";
import type {
  OptionKey,
  PaperDocument,
  PaperSection,
  Question,
  QuestionGroup,
  UnparsedBlock,
} from "./types.ts";

export interface ParsePasteOptions {
  subject_id?: string;
  entry?: "paste" | "clipboard" | "api" | "manual";
  preset?: "a4_1" | "b4_2";
  show_binding_line?: boolean;
  source_id?: string;
}

export interface ParseWarning {
  level: "warning" | "error";
  code: string;
  entity_id: string;
  field: string;
  message: string;
}

export interface ParsePasteResult {
  draft: PaperDocument;
  summary: {
    question_count: number;
    unparsed_count: number;
    missing_answer_count: number;
    original_numbers: number[];
  };
  warnings: ParseWarning[];
}

const KNOWN_SECTION_TYPES = new Set([
  "choice",
  "true_false",
  "reading",
  "cloze",
  "grammar",
  "word_bank",
  "translation",
  "fill",
  "calculation",
  "short_answer",
  "solution",
  "writing",
  "task_reading",
  "general",
]);

const SECTION_TYPE_ALIASES: Record<string, string> = {
  选择: "choice",
  选择题: "choice",
  单项选择: "choice",
  判断: "true_false",
  判断题: "true_false",
  是非: "true_false",
  是非题: "true_false",
  正误: "true_false",
  正误判断: "true_false",
  对错: "true_false",
  对错题: "true_false",
  "true/false": "true_false",
  "true-false": "true_false",
  true_false: "true_false",
  "t/f": "true_false",
  tf: "true_false",
  阅读: "reading",
  阅读理解: "reading",
  完形: "cloze",
  完形填空: "cloze",
  语法填空: "grammar",
  语填: "grammar",
  选词填空: "word_bank",
  翻译: "translation",
  填空: "fill",
  填空题: "fill",
  计算: "calculation",
  计算题: "calculation",
  简答: "short_answer",
  简答题: "short_answer",
  解答: "solution",
  解答题: "solution",
  写作: "writing",
  书面表达: "writing",
  作文: "writing",
  短写作: "writing",
  看词写句: "writing",
  造句: "writing",
  写句子: "writing",
  句型转换: "short_answer",
  改错: "short_answer",
  短文改错: "short_answer",
  任务型阅读: "task_reading",
  综合: "general",
};

const TITLE_RE = /^标题\s*[:：]\s*(.*)$/;
const SECTION_RE = /^大题\s*[:：]\s*(.*)$/;
const DIRECTION_RE = /^说明\s*[:：]\s*(.*)$/;
const PASSAGE_START_RE = /^材料\s*[:：]\s*(.*)$/;
const PASSAGE_END_RE = /^材料结束\s*$/;
const GROUP_END_RE = /^组结束\s*$/;
const PAPER_END_RE = /^试卷结束\s*$/;
const QUESTION_RE = /^(\d+)\s*[.．、]\s*(.*)$/;
const OPTION_RE = /^([A-H])\s*[.．、]\s*(.*)$/;
const SUBPART_RE = /^(?:[（(]\s*(\d{1,2})\s*[）)]|([①②③④⑤⑥⑦⑧⑨⑩]))\s*[.．、:：]?\s*(.+)$/;
const INLINE_SCORE_PREFIX_RE = /^[（(\[【]\s*(?:本题(?:共|满)?|本小题(?:共|满)?|分值\s*[:：]?)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]\s*/;
const INLINE_SCORE_SUFFIX_RE = /\s*[（(\[【]\s*(?:本题(?:共|满)?|本小题(?:共|满)?|共|分值\s*[:：]?)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)\]】]\s*$/;
const NON_CONTINUATION_LINE_RE = /^(?:图\s*[:：]|[一二三四五六七八九十]+[、.．]|[（(]?\s*每(?:小)?题\s*\d+(?:\.\d+)?\s*分\s*[）)]?[。；;]?$)/;
const POINTS_RE = /^分值\s*[:：]\s*(.*)$/;
const ANSWER_RE = /^(?:参考答案|参考范文|范文|答案)\s*[:：]\s*(.*)$/;
const WORD_BANK_LINE_RE =
  /^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$/i;

export function extractWordBankItems(rawItems: string): string[] {
  const text = String(rawItems || "").trim();
  if (!text) return [];
  const rawParts = /[|｜,，、;；\u3000]/.test(text)
    ? text.split(/[|｜,，、;；\u3000]+/)
    : text.split(/\s+/);
  return rawParts
    .map((p) => p.trim().replace(/^(?:[A-Z]|\d{1,2})\s*[.．、)）]\s*/, "").trim())
    .filter(Boolean);
}
const SECTION_SCORE_RE = /^(?:每(?:小)?题\s*)?(\d+(?:\.\d+)?)\s*(?:分)?$/;
const COLLAPSED_ANS_ITEM_RE = /^(\d+)\s*[.．、:：]\s*(.+)$/;
const EXPLANATION_RE = /^解析\s*[:：]\s*(.*)$/;
const RUBRIC_RE = /^(?:评分(?:标准|要点|细则)?)\s*[:：]\s*(.*)$/;
const RUBRIC_LEADING_PREFIX_RE = /^(?:(?:评分(?:标准|要点|细则)?|采分点)\s*[:：]\s*)+/;

function extractInlineScore(text: string): { stem: string; points?: number } {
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
  if (m) {
    const val = Number(m[1]);
    if (Number.isFinite(val) && val > 0) {
      const rest = s.slice(0, m.index).trim();
      return { stem: rest || s, points: val };
    }
  }
  return { stem: s };
}

export function stripRubricPrefix(text: string): string {
  return String(text || "").trim().replace(RUBRIC_LEADING_PREFIX_RE, "").trim();
}
const IMAGE_RE = /^图\s*[:：]\s*([a-f0-9]{64})(?:\s*\|\s*(.*))?$/;
const FENCE_RE = /^```[a-zA-Z0-9_-]*\s*$/;

function splitOutsideMath(text: string, separators: string, keepEmpty = false): string[] {
  const parts: string[] = [];
  let delimiter = "", start = 0;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === "\\" && i + 1 < text.length && ("$|" + separators).includes(text[i + 1])) {
      i++;
    } else if (ch === "$") {
      const token = text[i + 1] === "$" ? "$$" : "$";
      if (!delimiter) delimiter = token;
      else if (delimiter === token) delimiter = "";
      i += token.length - 1;
    } else if (!delimiter && separators.includes(ch)) {
      parts.push(text.slice(start, i).trim());
      start = i + 1;
    }
  }
  parts.push(text.slice(start).trim());
  return keepEmpty ? parts : parts.filter(Boolean);
}

function splitAnswers(rawVal: string): string[] {
  return splitOutsideMath(rawVal, "|").map(part => part.replace(/\\\|/g, "|"));
}

function lineSpans(rawSource: string): Array<[number, number, string]> {
  const spans: Array<[number, number, string]> = [];
  const n = rawSource.length;
  let pos = 0;
  while (pos < n) {
    const nl = rawSource.indexOf("\n", pos);
    let end: number;
    let nextPos: number;
    if (nl === -1) {
      end = n;
      nextPos = n;
    } else {
      end = nl > pos && rawSource[nl - 1] === "\r" ? nl - 1 : nl;
      nextPos = nl + 1;
    }
    spans.push([pos, end, rawSource.slice(pos, end)]);
    pos = nextPos;
  }
  return spans;
}

export function normalizeSectionType(rawType: string, title: string): [string, boolean] {
  const t = rawType.trim();
  const titleNorm = title.trim();
  // Specific title-based disambiguation when external AI writes generic type like "选择题" or "填空"
  if (/选词填空|方框选词/.test(titleNorm) && (!t || t === "填空" || t === "填空题" || t === "fill")) {
    return ["word_bank", true];
  }
  if (/语法填空|语填/.test(titleNorm) && (!t || t === "填空" || t === "填空题" || t === "fill")) {
    return ["grammar", true];
  }
  if (/任务型阅读|五选四/.test(titleNorm)) {
    return ["task_reading", true];
  }
  if (/完形/.test(titleNorm) && (!t || t === "选择" || t === "选择题" || t === "choice")) {
    return ["cloze", true];
  }
  if (/阅读理解/.test(titleNorm) && (!t || t === "选择" || t === "选择题" || t === "choice")) {
    return ["reading", true];
  }
  if (!t) {
    const mapped = SECTION_TYPE_ALIASES[titleNorm];
    if (mapped) return [mapped, true];
    return ["general", true];
  }
  const lower = t.toLowerCase();
  if (KNOWN_SECTION_TYPES.has(lower)) return [lower, true];
  if (t in SECTION_TYPE_ALIASES) return [SECTION_TYPE_ALIASES[t], true];
  if (lower in SECTION_TYPE_ALIASES) return [SECTION_TYPE_ALIASES[lower], true];
  return [t, false];
}

export function defaultQtype(sectionType: string, hasOptions: boolean): string {
  if (sectionType === "true_false") return "true_false";
  if (hasOptions) return "choice";
  const mapping: Record<string, string> = {
    reading: "choice",
    cloze: "choice",
    choice: "choice",
    true_false: "true_false",
    fill: "fill",
    grammar: "fill",
    word_bank: "fill",
    calculation: "solution",
    solution: "solution",
    short_answer: "short_answer",
    writing: "writing",
    translation: "short_answer",
    task_reading: "task_reading",
  };
  return mapping[sectionType] ?? "short_answer";
}

export function parsePasteTextOffline(
  rawSource: string,
  options: ParsePasteOptions = {}
): ParsePasteResult {
  if (typeof rawSource !== "string") {
    throw new Error("待解析文本必须是字符串。");
  }
  const subjectId = options.subject_id || "general";
  const entry =
    options.entry === "paste" ||
    options.entry === "clipboard" ||
    options.entry === "api" ||
    options.entry === "manual"
      ? options.entry
      : "paste";
  const preset = options.preset === "b4_2" ? "b4_2" : "a4_1";
  const showBindingLine = Boolean(options.show_binding_line);
  const sourceId = options.source_id || "src_1";

  const lines = lineSpans(rawSource);
  let title = "";
  const sections: PaperSection[] = [];
  const unparsedBlocks: UnparsedBlock[] = [];
  const parseWarnings: ParseWarning[] = [];

  let secSeq = 0;
  let grpSeq = 0;
  let qSeq = 0;
  let partSeq = 0;

  let currentSection: PaperSection | null = null;
  let currentSharedGroup: QuestionGroup | null = null;
  let currentQuestion: Question | null = null;
  let currentQFields = new Set<string>();
  let activeTarget:
    | "stem"
    | "subpart"
    | "option"
    | "answer"
    | "explanation"
    | "rubric"
    | "direction"
    | null = null;
  let lastEntityId: string | null = null;
  let pendingWordBankLine: string | null = null;
  const seenQNumbers: number[] = [];

  function parseCollapsedAnswers(rawVal: string): Array<{ num: number; ans: string }> {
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

  function hasUpcomingAnswerLine(fromIdx: number): boolean {
    let checked = 0;
    for (let k = fromIdx + 1; k < totalLines && checked < 6; k += 1) {
      const s = lines[k][2].trim();
      if (!s) continue;
      checked += 1;
      if (ANSWER_RE.test(s)) return true;
      if (SECTION_RE.test(s) || GROUP_END_RE.test(s) || PAPER_END_RE.test(s)) return false;
    }
    return false;
  }

  function hasUpcomingSubpart(fromIdx: number): boolean {
    for (let k = fromIdx + 1; k < totalLines; k += 1) {
      const s = lines[k][2].trim();
      if (!s) continue;
      if (SUBPART_RE.test(s)) return true;
      if (
        SECTION_RE.test(s) ||
        GROUP_END_RE.test(s) ||
        PAPER_END_RE.test(s) ||
        QUESTION_RE.test(s) ||
        EXPLANATION_RE.test(s) ||
        RUBRIC_RE.test(s)
      ) {
        return false;
      }
      return false;
    }
    return false;
  }

  function addUnparsed(start: number, end: number, reason: string): void {
    if (end <= start) return;
    const rawSlice = rawSource.slice(start, end);
    if (!rawSlice) return;
    unparsedBlocks.push({
      span: { source_id: sourceId, start, end },
      raw: rawSlice,
      after_id: lastEntityId,
      reason,
    });
  }

  function ensureSection(): PaperSection {
    if (currentSection === null) {
      secSeq += 1;
      currentSection = {
        id: `sec_${secSeq}`,
        title: "普通题组",
        section_type: "general",
        student_direction: "",
        groups: [],
      };
      sections.push(currentSection);
      lastEntityId = currentSection.id;
    }
    return currentSection;
  }

  const NON_SUBPART_SECTION_TYPES = new Set(["choice", "true_false", "cloze", "grammar", "word_bank", "writing"]);
  const NUM_SUBPART_START_RE = /^[（(]\s*\d{1,2}\s*[）)]/;
  const OPT_NORM_PREFIX_RE = /^\s*[A-H]\s*[.．、:：]\s*/;
  const EMBEDDED_OPT_LINE_RE = /^\s*([A-H])\s*[.．、:：]\s*(.+?)\s*$/;
  const INLINE_OPT_SEQ_RE = /(?:^|(?<=[\s）)？?。：:]))([A-H])\s*[.．、:：]\s*/g;

  function normOptCmp(text: string): string {
    return String(text || "")
      .normalize("NFKC")
      .trim()
      .replace(OPT_NORM_PREFIX_RE, "")
      .replace(/\s+/g, "")
      .toLowerCase();
  }

  function extractStemEmbeddedOpts(stem: string): { stem: string; opts: Array<{ key: OptionKey; text: string }> } {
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

  function remapChoiceRefs(qObj: Question, mapping: Map<string, OptionKey>): void {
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

  const INLINE_SUBPART_SPLIT_RE = /(?:^|(?<=[\s。：:；;？?！!\n]))[（(]\s*([1-9]\d?)\s*[）)]\s*/g;

  function splitInlineSubparts(stem: string): { lead: string; parts: string[] } {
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

  function finalizeQuestion(): void {
    if (currentQuestion !== null) {
      const secType = currentSection ? currentSection.section_type : "general";
      let opts = currentQuestion.options;
      if (secType !== "true_false" && currentQuestion.stem) {
        const extracted = extractStemEmbeddedOpts(currentQuestion.stem);
        if (extracted.opts.length > 0) {
          if (opts.length === 0) {
            currentQuestion.stem = extracted.stem;
            currentQuestion.options = extracted.opts;
            opts = currentQuestion.options;
          } else {
            const optMap = new Map(opts.map((o) => [o.key, o.text]));
            const diffs: string[] = [];
            if (extracted.opts.length !== opts.length) diffs.push("项数不一致");
            for (const so of extracted.opts) {
              const existing = optMap.get(so.key);
              if (existing === undefined || normOptCmp(so.text) !== normOptCmp(existing)) {
                diffs.push(so.key);
              }
            }
            if (diffs.length === 0) {
              currentQuestion.stem = extracted.stem;
              parseWarnings.push({
                level: "warning",
                code: "option_deduped",
                entity_id: currentQuestion.id,
                field: "options",
                message: `题目 ${currentQuestion.id} 题干重复内嵌了与选项列表一致的选项，已自动去重。`,
              });
            } else {
              const qSpan = currentQuestion.span ?? { source_id: sourceId, start: 0, end: 1 };
              const reason = `题目 ${currentQuestion.id} 存在冲突选项（题干内嵌选项与选项列表冲突：${diffs.slice(0, 4).join("/")}）`;
              unparsedBlocks.push({
                span: { ...qSpan },
                raw: currentQuestion.stem,
                after_id: currentQuestion.id,
                reason,
              });
              parseWarnings.push({
                level: "error",
                code: "option_conflict",
                entity_id: currentQuestion.id,
                field: "options",
                message: `${reason}，已阻断静默覆盖，请人工核对。`,
              });
            }
          }
        }
      }
      if (opts.length > 4) {
        const normSeen = new Map<string, OptionKey>();
        const deduped: Array<{ key: OptionKey; text: string }> = [];
        const keyMap = new Map<string, OptionKey>();
        for (const o of opts) {
          const nt = normOptCmp(o.text);
          if (nt && normSeen.has(nt)) {
            keyMap.set(o.key, normSeen.get(nt)!);
            continue;
          }
          const newK = String.fromCharCode(65 + deduped.length) as OptionKey;
          deduped.push({ key: newK, text: o.text });
          keyMap.set(o.key, newK);
          if (nt) normSeen.set(nt, newK);
        }
        if (deduped.length >= 2 && deduped.length < opts.length) {
          currentQuestion.options = deduped;
          opts = deduped;
          remapChoiceRefs(currentQuestion, keyMap);
          parseWarnings.push({
            level: "warning",
            code: "option_deduped",
            entity_id: currentQuestion.id,
            field: "options",
            message: `题目 ${currentQuestion.id} 存在重复选项，已自动去重并重映射答案与解析。`,
          });
        }
      }
      if (
        currentQuestion.subparts.length === 0 &&
        opts.length === 0 &&
        !NON_SUBPART_SECTION_TYPES.has(secType) &&
        currentQuestion.stem
      ) {
        const splitRes = splitInlineSubparts(currentQuestion.stem);
        if (splitRes.parts.length >= 2) {
          currentQuestion.stem = splitRes.lead;
          for (const rawPt of splitRes.parts) {
            partSeq += 1;
            const extractedPt = extractInlineScore(rawPt);
            currentQuestion.subparts.push({
              id: `part_${partSeq}`,
              stem: extractedPt.stem,
              answers: [],
              ...(extractedPt.points !== undefined ? { points_value: extractedPt.points } : {}),
              media: [],
            });
          }
        }
      }
      if (secType === "true_false" || isBinaryTfOptions(opts)) {
        if (isBinaryTfOptions(opts)) {
          currentQuestion.answers = currentQuestion.answers.map((a) =>
            mapTfAnswerFromOptions(a, opts)
          );
          currentQuestion.options = [];
        }
        currentQuestion.qtype = "true_false";
      } else {
        currentQuestion.qtype = defaultQtype(secType, opts.length > 0);
      }
    }
    currentQuestion = null;
    currentQFields = new Set<string>();
    activeTarget = null;
  }

  let i = 0;
  const totalLines = lines.length;
  while (i < totalLines) {
    const [start, end, line] = lines[i];
    const dialogue = activeTarget === "stem" && currentQuestion !== null &&
      /^[—–]/.test(currentQuestion.stem.trimStart()) && /^[—–]/.test(line.trimStart()) &&
      /[\p{L}\p{N}]/u.test(line)
    const secTypeNow = currentSection ? currentSection.section_type : "general";
    const indentedSubpart =
      line.startsWith("  ") &&
      (activeTarget === "stem" || activeTarget === "subpart") &&
      currentQuestion !== null &&
      !NON_SUBPART_SECTION_TYPES.has(secTypeNow) &&
      !currentQFields.has("answer") &&
      !currentQFields.has("explanation") &&
      currentQuestion.rubric.length === 0 &&
      currentQuestion.options.length === 0 &&
      NUM_SUBPART_START_RE.test(line.slice(2).trim());
    if ((line.startsWith("  ") || dialogue) && activeTarget !== null && !indentedSubpart) {
      const cont = line.startsWith("  ") ? line.slice(2) : line;
      if (activeTarget === "stem" && currentQuestion !== null) {
        currentQuestion.stem = currentQuestion.stem ? `${currentQuestion.stem}\n${cont}` : cont;
        if (currentQuestion.span) currentQuestion.span.end = end;
      } else if (
        activeTarget === "subpart" &&
        currentQuestion !== null &&
        currentQuestion.subparts.length > 0
      ) {
        const part = currentQuestion.subparts[currentQuestion.subparts.length - 1];
        let contText = cont;
        if (part.points_value === undefined) {
          const extracted = extractInlineScore(contText);
          if (extracted.points !== undefined) {
            part.points_value = extracted.points;
            contText = extracted.stem;
          }
        }
        part.stem = part.stem ? `${part.stem}\n${contText}` : contText;
        if (currentQuestion.span) currentQuestion.span.end = end;
      } else if (
        activeTarget === "option" &&
        currentQuestion !== null &&
        currentQuestion.options.length > 0
      ) {
        const opt = currentQuestion.options[currentQuestion.options.length - 1];
        opt.text = opt.text ? `${opt.text}\n${cont}` : cont;
        if (currentQuestion.span) currentQuestion.span.end = end;
      } else if (activeTarget === "explanation" && currentQuestion !== null) {
        currentQuestion.explanation = currentQuestion.explanation
          ? `${currentQuestion.explanation}\n${cont}`
          : cont;
        if (currentQuestion.span) currentQuestion.span.end = end;
      } else if (activeTarget === "answer" && currentQuestion !== null) {
        const extra = splitAnswers(cont);
        currentQuestion.answers.push(...extra);
        if (currentQuestion.span) currentQuestion.span.end = end;
      } else if (activeTarget === "direction" && currentSection !== null) {
        currentSection.student_direction = currentSection.student_direction
          ? `${currentSection.student_direction}\n${cont}`
          : cont;
      }
      i += 1;
      continue;
    }

    const stripped = line.trim();
    if (!stripped) {
      activeTarget = null;
      i += 1;
      continue;
    }

    if (FENCE_RE.test(stripped)) {
      activeTarget = null;
      i += 1;
      continue;
    }

    if (PAPER_END_RE.test(stripped)) {
      finalizeQuestion();
      currentSharedGroup = null;
      break;
    }

    let m = TITLE_RE.exec(stripped);
    if (m) {
      if (title && sections.length === 0) {
        addUnparsed(start, end, "重复的标题行");
      } else if (sections.length > 0) {
        addUnparsed(start, end, "试卷正文中出现额外的标题行");
      } else {
        title = m[1].trim();
      }
      activeTarget = null;
      i += 1;
      continue;
    }

    m = SECTION_RE.exec(stripped);
    if (m) {
      finalizeQuestion();
      currentSharedGroup = null;
      const rawParts = splitOutsideMath(m[1], "|", true);
      const secTitle = rawParts[0] ? rawParts[0] : `大题 ${secSeq + 1}`;
      const rawType = rawParts.length >= 2 ? rawParts[1] : "";
      const [secType, known] = normalizeSectionType(rawType, secTitle);
      secSeq += 1;
      const secObj: PaperSection = {
        id: `sec_${secSeq}`,
        title: secTitle,
        section_type: secType,
        student_direction: "",
        groups: [],
      };
      if (rawParts.length >= 3 && rawParts[2]) {
        const sm = SECTION_SCORE_RE.exec(rawParts[2].trim());
        const scoreVal = sm ? Number(sm[1]) : Number(rawParts[2]);
        if (!Number.isFinite(scoreVal) || scoreVal < 0) {
          addUnparsed(start, end, `大题每题分值无法解析：${rawParts[2]}`);
        } else {
          secObj.score_each = Number.isInteger(scoreVal) ? scoreVal : scoreVal;
        }
      }
      if (!known) {
        parseWarnings.push({
          level: "warning",
          code: "unknown_section_type",
          entity_id: secObj.id,
          field: "section_type",
          message: `未识别的大题题型“${secType}”，已保留标签，请人工确认。`,
        });
      }
      sections.push(secObj);
      currentSection = secObj;
      lastEntityId = secObj.id;
      activeTarget = null;
      i += 1;
      continue;
    }

    m = DIRECTION_RE.exec(stripped);
    if (m) {
      const sec = ensureSection();
      if (sec.student_direction) {
        addUnparsed(start, end, "重复的说明字段");
        activeTarget = null;
      } else {
        sec.student_direction = m[1].trim();
        activeTarget = "direction";
      }
      i += 1;
      continue;
    }

    if (GROUP_END_RE.test(stripped)) {
      finalizeQuestion();
      if (currentSharedGroup === null) {
        addUnparsed(start, end, "多余的组结束标记");
      } else {
        currentSharedGroup = null;
      }
      i += 1;
      continue;
    }

    m = WORD_BANK_LINE_RE.exec(stripped);
    if (m && currentQuestion === null && currentSharedGroup === null) {
      pendingWordBankLine = stripped;
      activeTarget = null;
      i += 1;
      continue;
    }

    m = PASSAGE_START_RE.exec(stripped);
    if (m) {
      finalizeQuestion();
      currentSharedGroup = null;
      const firstRest = m[1].trim();
      const bodyLines: string[] = [];
      if (pendingWordBankLine) {
        bodyLines.push(pendingWordBankLine);
        pendingWordBankLine = null;
      }
      if (firstRest) bodyLines.push(firstRest);
      let nextIdx: number | null = null;
      let autoClosed = false;
      // First pass: check if an explicit 材料结束 closes this passage before the next section/group boundary
      let explicitEndIdx: number | null = null;
      for (let k = i + 1; k < totalLines; k += 1) {
        const ks = lines[k][2].trim();
        if (PASSAGE_END_RE.test(ks)) {
          explicitEndIdx = k;
          break;
        }
        if (SECTION_RE.test(ks) || GROUP_END_RE.test(ks)) {
          break;
        }
      }
      if (explicitEndIdx !== null) {
        for (let k = i + 1; k < explicitEndIdx; k += 1) {
          bodyLines.push(lines[k][2]);
        }
        nextIdx = explicitEndIdx + 1;
      } else {
        let j = i + 1;
        while (j < totalLines) {
          const nextLine = lines[j][2];
          const nextStripped = nextLine.trim();
          if (
            SECTION_RE.test(nextStripped) ||
            GROUP_END_RE.test(nextStripped) ||
            PAPER_END_RE.test(nextStripped) ||
            QUESTION_RE.test(nextStripped) ||
            ANSWER_RE.test(nextStripped) ||
            (/^A\s*[.．、]/.test(nextStripped) && hasUpcomingAnswerLine(j))
          ) {
            nextIdx = j;
            autoClosed = true;
            break;
          }
          bodyLines.push(nextLine);
          j += 1;
        }
      }
      if (nextIdx === null) {
        const eofEnd = lines[lines.length - 1][1];
        addUnparsed(start, eofEnd, "材料未闭合（缺少“材料结束”标记）");
        break;
      }
      const sec = ensureSection();
      grpSeq += 1;
      const passageStr = bodyLines.join("\n").trim();
      let wordBankItems: string[] = [];
      for (const ln of bodyLines) {
        const sLn = ln.trim();
        if (!sLn) continue;
        const wbM = WORD_BANK_LINE_RE.exec(sLn);
        if (wbM) {
          wordBankItems = extractWordBankItems(wbM[1]);
        }
        break;
      }
      const grpObj: QuestionGroup = {
        id: `grp_${grpSeq}`,
        passage_body: passageStr,
        ...(wordBankItems.length > 0 ? { word_bank: wordBankItems } : {}),
        media: [],
        questions: [],
      };
      if (autoClosed) {
        parseWarnings.push({
          level: "warning",
          code: "passage_auto_closed",
          entity_id: grpObj.id,
          field: "passage_body",
          message: "检测到材料缺少「材料结束」标记，已在后续题号/协议边界自动闭合。",
        });
      }
      sec.groups.push(grpObj);
      currentSharedGroup = grpObj;
      lastEntityId = grpObj.id;
      i = nextIdx;
      continue;
    }

    if (PASSAGE_END_RE.test(stripped)) {
      addUnparsed(start, end, "未匹配“材料：”的游离“材料结束”标记");
      i += 1;
      continue;
    }

    m = QUESTION_RE.exec(stripped);
    if (m) {
      const maybeOpt = currentQuestion !== null ? OPTION_RE.exec(m[2].trim()) : null;
      if (maybeOpt && currentQuestion !== null) {
        const optKey = maybeOpt[1] as OptionKey;
        const optText = maybeOpt[2].trim();
        const existingKeys = new Set(currentQuestion.options.map((o) => o.key));
        if (!existingKeys.has(optKey)) {
          currentQuestion.options.push({ key: optKey, text: optText });
          if (currentQuestion.span) currentQuestion.span.end = end;
          activeTarget = "option";
          i += 1;
          continue;
        }
      }
      finalizeQuestion();
      const sec = ensureSection();
      const origNo = Number.parseInt(m[1], 10);
      seenQNumbers.push(origNo);
      const extractedStem = extractInlineScore(m[2].trim());
      const stemText = extractedStem.stem;
      let targetGrp: QuestionGroup;
      if (currentSharedGroup !== null) {
        targetGrp = currentSharedGroup;
      } else {
        grpSeq += 1;
        targetGrp = {
          id: `grp_${grpSeq}`,
          passage_body: "",
          media: [],
          questions: [],
        };
        sec.groups.push(targetGrp);
      }
      qSeq += 1;
      const qObj: Question = {
        id: `q_${qSeq}`,
        qtype: defaultQtype(sec.section_type, false),
        stem: stemText,
        options: [],
        answers: [],
        explanation: "",
        ...(extractedStem.points !== undefined ? { points_value: extractedStem.points } : {}),
        subparts: [],
        rubric: [],
        media: [],
        span: { source_id: sourceId, start, end },
      };
      targetGrp.questions.push(qObj);
      currentQuestion = qObj;
      currentQFields = new Set<string>();
      lastEntityId = qObj.id;
      activeTarget = "stem";
      i += 1;
      continue;
    }

    m = OPTION_RE.exec(stripped);
    if (m) {
      if (currentQuestion === null && currentSharedGroup !== null && m[1] === "A" && hasUpcomingAnswerLine(i)) {
        const sec = ensureSection();
        qSeq += 1;
        const inferredNo = seenQNumbers.length ? seenQNumbers[seenQNumbers.length - 1] + 1 : 1;
        seenQNumbers.push(inferredNo);
        const qObj: Question = {
          id: `q_${qSeq}`,
          qtype: defaultQtype(sec.section_type, true),
          stem: `(${inferredNo})____`,
          options: [],
          answers: [],
          explanation: "",
          subparts: [],
          rubric: [],
          media: [],
          span: { source_id: sourceId, start, end },
        };
        currentSharedGroup.questions.push(qObj);
        currentQuestion = qObj;
        currentQFields = new Set<string>();
        lastEntityId = qObj.id;
      }
      if (currentQuestion === null) {
        addUnparsed(start, end, "无归属的选项行");
        activeTarget = null;
      } else {
        const optKey = m[1] as OptionKey;
        const optText = m[2].trim();
        const existingOpt = currentQuestion.options.find((o) => o.key === optKey);
        if (existingOpt) {
          if (normOptCmp(existingOpt.text) === normOptCmp(optText)) {
            parseWarnings.push({
              level: "warning",
              code: "option_deduped",
              entity_id: currentQuestion.id,
              field: "options",
              message: `题目 ${currentQuestion.id} 存在重复且内容一致的选项 ${optKey}，已自动去重。`,
            });
          } else {
            const reason = `题目 ${currentQuestion.id} 存在冲突选项 ${optKey}（已有「${existingOpt.text.slice(0, 24)}」 vs 冲突「${optText.slice(0, 24)}」）`;
            addUnparsed(start, end, reason);
            parseWarnings.push({
              level: "error",
              code: "option_conflict",
              entity_id: currentQuestion.id,
              field: "options",
              message: `${reason}，已阻断静默覆盖，请人工核对。`,
            });
          }
          activeTarget = null;
        } else {
          currentQuestion.options.push({ key: optKey, text: optText });
          if (currentQuestion.span) currentQuestion.span.end = end;
          activeTarget = "option";
        }
      }
      i += 1;
      continue;
    }

    m = POINTS_RE.exec(stripped);
    if (m) {
      if (currentQuestion === null) {
        addUnparsed(start, end, "无归属的分值字段");
      } else if (currentQFields.has("points")) {
        addUnparsed(start, end, "重复的分值字段");
      } else {
        const rawPts = m[1].trim();
        const pts = Number(rawPts);
        if (!rawPts || !Number.isFinite(pts) || pts < 0) {
          addUnparsed(start, end, `无法解析的分值：${rawPts}`);
        } else {
          currentQuestion.points_value = pts;
          currentQFields.add("points");
          if (currentQuestion.span) currentQuestion.span.end = end;
        }
      }
      activeTarget = null;
      i += 1;
      continue;
    }

    m = ANSWER_RE.exec(stripped);
    if (m) {
      const collapsed = parseCollapsedAnswers(m[1]);
      if (collapsed.length >= 2 && currentSharedGroup !== null) {
        const existingQ = currentQuestion;
        const sec = ensureSection();
        if (existingQ !== null) {
          // E.g. Task-based reading where Q20 was mistakenly numbered 16. and answers for 16-19 were collapsed below it
          const existingIdx = currentSharedGroup.questions.indexOf(existingQ);
          const synth: Question[] = [];
          for (const item of collapsed) {
            qSeq += 1;
            seenQNumbers.push(item.num);
            synth.push({
              id: `q_${qSeq}`,
              qtype: defaultQtype(sec.section_type, false),
              stem: `(${item.num})____`,
              options: [],
              answers: [item.ans],
              explanation: "",
              subparts: [],
              rubric: [],
              media: [],
              span: { source_id: sourceId, start, end },
            });
          }
          if (existingIdx >= 0) {
            currentSharedGroup.questions.splice(existingIdx, 0, ...synth);
          } else {
            currentSharedGroup.questions.push(...synth);
          }
          lastEntityId = existingQ.id;
          activeTarget = null;
        } else {
          for (const item of collapsed) {
            qSeq += 1;
            seenQNumbers.push(item.num);
            const qObj: Question = {
              id: `q_${qSeq}`,
              qtype: defaultQtype(sec.section_type, false),
              stem: `(${item.num})____`,
              options: [],
              answers: [item.ans],
              explanation: "",
              subparts: [],
              rubric: [],
              media: [],
              span: { source_id: sourceId, start, end },
            };
            currentSharedGroup.questions.push(qObj);
            currentQuestion = qObj;
            currentQFields = new Set<string>(["answer"]);
            lastEntityId = qObj.id;
          }
          activeTarget = null;
        }
        i += 1;
        continue;
      }
      if (
        currentQuestion === null &&
        currentSection !== null &&
        currentSection.section_type === "writing" &&
        currentSection.student_direction &&
        (/^(?:参考范文|范文)\s*[:：]/.test(stripped) || QUESTION_RE.test(currentSection.student_direction.trim()))
      ) {
        grpSeq += 1;
        qSeq += 1;
        const qObj: Question = {
          id: `q_${qSeq}`,
          qtype: "writing",
          stem: currentSection.student_direction,
          options: [],
          answers: m[1].trim() ? [m[1].trim()] : [],
          explanation: "",
          subparts: [],
          rubric: [],
          media: [],
          span: { source_id: sourceId, start, end },
        };
        currentSection.student_direction = "";
        currentSection.groups.push({ id: `grp_${grpSeq}`, passage_body: "", media: [], questions: [qObj] });
        currentQuestion = qObj;
        currentQFields = new Set<string>(["answer"]);
        lastEntityId = qObj.id;
        activeTarget = "answer";
        i += 1;
        continue;
      }
      if (currentQuestion === null) {
        addUnparsed(start, end, "无归属的答案字段");
        activeTarget = null;
      } else if (
        currentQuestion.subparts.length > 0 &&
        !currentQFields.has("answer") &&
        currentQuestion.subparts[currentQuestion.subparts.length - 1].answers.length === 0 &&
        (hasUpcomingSubpart(i) ||
          currentQuestion.subparts.slice(0, -1).some((sp) => sp.answers.length > 0))
      ) {
        currentQuestion.subparts[currentQuestion.subparts.length - 1].answers = splitAnswers(m[1]);
        if (currentQuestion.span) currentQuestion.span.end = end;
        activeTarget = "subpart";
      } else if (currentQFields.has("answer")) {
        addUnparsed(start, end, "重复的答案字段");
        activeTarget = null;
      } else {
        currentQuestion.answers = splitAnswers(m[1]);
        currentQFields.add("answer");
        if (currentQuestion.span) currentQuestion.span.end = end;
        activeTarget = "answer";
      }
      i += 1;
      continue;
    }

    m = EXPLANATION_RE.exec(stripped);
    if (m) {
      if (currentQuestion === null) {
        addUnparsed(start, end, "无归属的解析字段");
        activeTarget = null;
      } else if (currentQFields.has("explanation")) {
        addUnparsed(start, end, "重复的解析字段");
        activeTarget = null;
      } else {
        currentQuestion.explanation = m[1].trim();
        currentQFields.add("explanation");
        if (currentQuestion.span) currentQuestion.span.end = end;
        activeTarget = "explanation";
      }
      i += 1;
      continue;
    }

    m = RUBRIC_RE.exec(stripped);
    if (m) {
      if (currentQuestion === null) {
        addUnparsed(start, end, "无归属的评分字段");
        activeTarget = null;
      } else {
        const items = splitOutsideMath(m[1], "|；;")
          .map((s) => stripRubricPrefix(s))
          .filter(Boolean);
        currentQuestion.rubric.push(...items);
        if (currentQuestion.span) currentQuestion.span.end = end;
        activeTarget = "rubric";
      }
      i += 1;
      continue;
    }

    m = IMAGE_RE.exec(stripped);
    if (m) {
      const imgItem = {
        type: "image" as const,
        asset_id: m[1],
        alt: (m[2] ?? "").trim() || "题图",
      };
      if (currentQuestion !== null) {
        currentQuestion.media.push(imgItem);
        if (currentQuestion.span) currentQuestion.span.end = end;
      } else if (currentSharedGroup !== null) {
        currentSharedGroup.media.push(imgItem);
      } else {
        addUnparsed(start, end, "无归属的题图行");
      }
      activeTarget = null;
      i += 1;
      continue;
    }

    m = SUBPART_RE.exec(stripped);
    if (m && currentQuestion !== null) {
      if (
        !currentQFields.has("answer") &&
        !currentQFields.has("explanation") &&
        currentQuestion.rubric.length === 0 &&
        currentQuestion.options.length === 0
      ) {
        partSeq += 1;
        const extractedPart = extractInlineScore(m[3].trim());
        currentQuestion.subparts.push({
          id: `part_${partSeq}`,
          stem: extractedPart.stem,
          answers: [],
          ...(extractedPart.points !== undefined ? { points_value: extractedPart.points } : {}),
          media: [],
        });
        if (currentQuestion.span) currentQuestion.span.end = end;
        activeTarget = "subpart";
        i += 1;
        continue;
      }
      if (activeTarget === "answer") {
        currentQuestion.answers.push(stripped);
        if (currentQuestion.span) currentQuestion.span.end = end;
        i += 1;
        continue;
      }
      if (activeTarget === "explanation") {
        currentQuestion.explanation = currentQuestion.explanation
          ? `${currentQuestion.explanation}\n${stripped}`
          : stripped;
        if (currentQuestion.span) currentQuestion.span.end = end;
        i += 1;
        continue;
      }
      if (activeTarget === "rubric") {
        currentQuestion.rubric.push(stripped);
        if (currentQuestion.span) currentQuestion.span.end = end;
        i += 1;
        continue;
      }
    }

    if (
      currentQuestion !== null &&
      (activeTarget === "stem" || activeTarget === "subpart") &&
      !currentQFields.has("answer") &&
      !currentQFields.has("explanation") &&
      currentQuestion.rubric.length === 0 &&
      currentQuestion.options.length === 0 &&
      !NON_CONTINUATION_LINE_RE.test(stripped)
    ) {
      if (activeTarget === "subpart" && currentQuestion.subparts.length > 0) {
        const part = currentQuestion.subparts[currentQuestion.subparts.length - 1];
        let contText = stripped;
        if (part.points_value === undefined) {
          const extracted = extractInlineScore(contText);
          if (extracted.points !== undefined) {
            part.points_value = extracted.points;
            contText = extracted.stem;
          }
        }
        part.stem = part.stem ? `${part.stem}\n${contText}` : contText;
      } else {
        let contText = stripped;
        if (currentQuestion.points_value === undefined) {
          const extracted = extractInlineScore(contText);
          if (extracted.points !== undefined) {
            currentQuestion.points_value = extracted.points;
            contText = extracted.stem;
          }
        }
        currentQuestion.stem = currentQuestion.stem
          ? `${currentQuestion.stem}\n${contText}`
          : contText;
      }
      if (currentQuestion.span) currentQuestion.span.end = end;
      i += 1;
      continue;
    }

    addUnparsed(start, end, "未识别的游离文本或歧义行");
    activeTarget = null;
    i += 1;
  }

  finalizeQuestion();

  if (seenQNumbers.length >= 2) {
    const startNo = seenQNumbers[0];
    const isContiguousFromStart = seenQNumbers.every((n, idx) => n === startNo + idx);
    const isContiguousFromOne = seenQNumbers.every((n, idx) => n === idx + 1);
    if (!isContiguousFromStart && !isContiguousFromOne) {
      parseWarnings.push({
        level: "warning",
        code: "question_number_discontinuity",
        entity_id: sections[0]?.id ?? "paper",
        field: "sections",
        message: `原始题号存在断续（[${seenQNumbers.join(", ")}]），出卷时已按顺序连续重排。`,
      });
    }
  }

  // Keep JS slicing in UTF-16 throughout parsing. Persist only Unicode code-point offsets.
  if (/[\uD800-\uDBFF][\uDC00-\uDFFF]/.test(rawSource)) {
    const offsets = sourceOffsets(rawSource);
    function convert(span?: { start: number; end: number }) {
      if (!span) return;
      span.start = offsets.toCodePoint(span.start);
      span.end = offsets.toCodePoint(span.end);
    }
    for (const section of sections) for (const group of section.groups)
      for (const question of group.questions) convert(question.span);
    for (const block of unparsedBlocks) convert(block.span);
  }

  const inferredGrade = title ? gradeFromTitle(title) : undefined;
  const headerSlice = `${title}\n${rawSource.split(/^\s*1\s*[.．、]/m)[0] ?? ""}`;
  const inferredMinutes = extractDurationMinutes(headerSlice);
  const draft: PaperDocument = {
    schema_version: "1.0",
    meta: {
      id: "",
      revision: 0,
      version_digest: "",
      updated_at: "",
      title: title || "未命名试卷",
      subject_id: subjectId,
      ...(inferredGrade ? { grade: inferredGrade } : {}),
      ...(inferredMinutes !== undefined ? { minutes: inferredMinutes } : {}),
      print_profile: {
        preset,
        show_binding_line: showBindingLine,
      },
    },
    sources: [
      {
        id: sourceId,
        entry,
        raw_source: rawSource,
      },
    ],
    sections,
    unparsed_blocks: unparsedBlocks,
  };

  let questionCount = 0;
  let missingAnswerCount = 0;
  for (const s of sections) {
    for (const g of s.groups) {
      for (const q of g.questions) {
        questionCount += 1;
        const hasAnswers = q.answers.length > 0;
        const hasCompleteSubparts =
          q.subparts.length > 0 && q.subparts.every((p: { answers: string[] }) => p.answers.length > 0);
        if (!hasAnswers && !hasCompleteSubparts) {
          missingAnswerCount += 1;
        }
      }
    }
  }

  return {
    draft,
    summary: {
      question_count: questionCount,
      unparsed_count: unparsedBlocks.length,
      missing_answer_count: missingAnswerCount,
      original_numbers: seenQNumbers,
    },
    warnings: parseWarnings,
  };
}
