import { isBinaryTfOptions, mapTfAnswerFromOptions } from "../constants.ts";
import type { OptionKey, PaperSection, Question, UnparsedBlock } from "../types.ts";
import type { ParseWarning } from "./context.ts";
import {
  NON_SUBPART_SECTION_TYPES,
  extractInlineScore,
  extractStemEmbeddedOpts,
  normOptCmp,
  remapChoiceRefs,
  splitInlineSubparts,
} from "./questions.ts";
import { defaultQtype } from "./sections.ts";

function nestedAnswers(answers: string[], count: number): string[] {
  if (count < 2 || answers.length <= count) return answers;
  const groups: string[][] = [];
  let cases = 0;
  for (const line of answers) {
    const marker = /^[（(](\d{1,2})[）)]/.exec(line);
    const group = groups[groups.length - 1];
    if (marker) {
      if (Number(marker[1]) !== groups.length + 1 || cases === 1) return answers;
      groups.push([line]);
      cases = 0;
    } else if (group && cases < 20 && line.startsWith(String.fromCharCode(0x2460 + cases)) &&
        (cases === 0 ? /[：:]$/.test(group[0]) : group.length === cases + 1)) {
      group.push(line);
      cases++;
    } else if (group && cases >= 2 && /^(?:所以|综上|因此|故|由此|∴)/.test(line)) {
      group.push(line);
    } else return answers;
  }
  return groups.length === count && cases !== 1 ? groups.map(g=>g.join("\n")) : answers;
}

export function finishQuestion(
  currentQuestion: Question | null, currentSection: PaperSection | null,
  partSeq: number, sourceId: string, parseWarnings: ParseWarning[], unparsedBlocks: UnparsedBlock[],
): number {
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
    currentQuestion.answers = nestedAnswers(currentQuestion.answers, currentQuestion.subparts.length);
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
  return partSeq;
}
