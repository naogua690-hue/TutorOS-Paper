import type { OptionKey, PaperSection, Question, QuestionGroup, UnparsedBlock } from "../types.ts";
import { hasUpcomingAnswerLine, hasUpcomingNextSubpart, hasUpcomingSubpart } from "./context.ts";
import type { ParsePasteOptions, ParsePasteResult, ParseWarning } from "./context.ts";
import { splitAnswers, splitOutsideMath, stripRubricPrefix } from "./delimiters.ts";
import { finishQuestion } from "./finalize.ts";
import {
  ANSWER_RE,
  DIRECTION_RE,
  EXPLANATION_RE,
  FENCE_RE,
  GROUP_END_RE,
  IMAGE_RE,
  MINUTES_RE,
  NON_CONTINUATION_LINE_RE,
  OPTION_RE,
  PAPER_END_RE,
  PASSAGE_END_RE,
  PASSAGE_START_RE,
  POINTS_RE,
  QUESTION_RE,
  RUBRIC_RE,
  SECTION_RE,
  SECTION_SCORE_RE,
  SUBPART_RE,
  TITLE_RE,
  WORD_BANK_LINE_RE,
} from "./grammar.ts";
import {
  NON_SUBPART_SECTION_TYPES,
  NUM_SUBPART_START_RE,
  extractInlineScore,
  normOptCmp,
  parseCollapsedAnswers,
} from "./questions.ts";
import { buildResult } from "./result.ts";
import { defaultQtype, extractWordBankItems, normalizeSectionType } from "./sections.ts";
import { lineSpans } from "./source.ts";

const RUBRIC_SCORE_HINT_RE = /[（(]\s*\d+(?:\.\d+)?\s*分\s*[）)]|(?:^|[^获赢未不少])得\s*\d+(?:\.\d+)?\s*分/;

function looksLikeNextQuestionAhead(lines: Array<[number, number, string]>, idx: number): boolean {
  const limit = Math.min(lines.length, idx + 25);
  for (let j = idx + 1; j < limit; j += 1) {
    const st = lines[j][2].trim();
    if (!st) continue;
    if (
      SECTION_RE.test(st) ||
      PASSAGE_START_RE.test(st) ||
      PASSAGE_END_RE.test(st) ||
      GROUP_END_RE.test(st) ||
      PAPER_END_RE.test(st) ||
      QUESTION_RE.test(st)
    ) {
      return false;
    }
    if (
      POINTS_RE.test(st) ||
      ANSWER_RE.test(st) ||
      EXPLANATION_RE.test(st) ||
      RUBRIC_RE.test(st) ||
      OPTION_RE.test(st)
    ) {
      return true;
    }
  }
  return false;
}

function isNumberedRubricContinuation(
  currentQuestion: Question,
  itemNo: number,
  lastQno: number,
  stripped: string,
  lines: Array<[number, number, string]>,
  idx: number
): boolean {
  if (itemNo < lastQno) return true;
  if (looksLikeNextQuestionAhead(lines, idx)) return false;
  if (!RUBRIC_SCORE_HINT_RE.test(stripped)) return false;
  if (itemNo === 1 && lastQno === 1) return true;
  const existingRubric = currentQuestion.rubric || [];
  if (existingRubric.length > 0) {
    const prevM = QUESTION_RE.exec(String(existingRubric[existingRubric.length - 1]).trim());
    if (prevM && Number.parseInt(prevM[1], 10) === itemNo - 1) {
      return true;
    }
  }
  return false;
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
  let explicitMinutes: number | undefined;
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
  let answerIsEssay = false;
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

  function finalizeQuestion(): void {
    partSeq = finishQuestion(
      currentQuestion, currentSection, partSeq, sourceId, parseWarnings, unparsedBlocks,
    );
    currentQuestion = null;
    currentQFields = new Set<string>();
    answerIsEssay = false;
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
    const softIndentedCont =
      (activeTarget === "answer" || activeTarget === "explanation") &&
      currentQuestion !== null &&
      line.startsWith(" ") &&
      !line.startsWith("  ") &&
      line.trim().length > 0 &&
      !SECTION_RE.test(line.trim()) &&
      !ANSWER_RE.test(line.trim()) &&
      !EXPLANATION_RE.test(line.trim()) &&
      !RUBRIC_RE.test(line.trim()) &&
      !QUESTION_RE.test(line.trim());
    if ((line.startsWith("  ") || softIndentedCont || dialogue) && activeTarget !== null && !indentedSubpart) {
      const cont = line.startsWith("  ") ? line.slice(2) : softIndentedCont ? line.trimStart() : line;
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

    m = MINUTES_RE.exec(stripped);
    if (m && sections.length === 0) {
      const parsedMin = Number.parseInt(m[1], 10);
      if (parsedMin > 0 && parsedMin <= 600 && explicitMinutes === undefined) {
        explicitMinutes = parsedMin;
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
            (/^A\s*[.．、]/.test(nextStripped) && hasUpcomingAnswerLine(lines, j))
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
      if (activeTarget === "rubric" && currentQuestion !== null) {
        const itemNo = Number.parseInt(m[1], 10);
        const lastQno = seenQNumbers.length ? seenQNumbers[seenQNumbers.length - 1] : 0;
        if (isNumberedRubricContinuation(currentQuestion, itemNo, lastQno, stripped, lines, i)) {
          currentQuestion.rubric.push(stripped);
          if (currentQuestion.span) currentQuestion.span.end = end;
          i += 1;
          continue;
        }
      }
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
      const rawBody = m[2].trim();
      const firstSubpartMatch = !NON_SUBPART_SECTION_TYPES.has(sec.section_type)
        ? /^[（(]\s*1\s*[）)]\s*(.+)$/.exec(rawBody)
        : null;
      const promoteFirstSubpart = Boolean(firstSubpartMatch && hasUpcomingNextSubpart(lines, i));
      const extractedFirstPart = promoteFirstSubpart && firstSubpartMatch
        ? extractInlineScore(firstSubpartMatch[1].trim())
        : null;
      const extractedStem = promoteFirstSubpart ? { stem: "" } : extractInlineScore(rawBody);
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
      const initialSubparts: Question["subparts"] = [];
      if (promoteFirstSubpart && extractedFirstPart) {
        partSeq += 1;
        initialSubparts.push({
          id: `part_${partSeq}`,
          stem: extractedFirstPart.stem,
          answers: [],
          ...(extractedFirstPart.points !== undefined ? { points_value: extractedFirstPart.points } : {}),
          media: [],
        });
      }
      const qObj: Question = {
        id: `q_${qSeq}`,
        qtype: defaultQtype(sec.section_type, false),
        stem: stemText,
        options: [],
        answers: [],
        explanation: "",
        ...(extractedStem.points !== undefined ? { points_value: extractedStem.points } : {}),
        subparts: initialSubparts,
        rubric: [],
        media: [],
        span: { source_id: sourceId, start, end },
      };
      targetGrp.questions.push(qObj);
      currentQuestion = qObj;
      currentQFields = new Set<string>();
      lastEntityId = qObj.id;
      activeTarget = promoteFirstSubpart ? "subpart" : "stem";
      i += 1;
      continue;
    }

    m = OPTION_RE.exec(stripped);
    if (m) {
      if (currentQuestion === null && currentSharedGroup !== null && m[1] === "A" && hasUpcomingAnswerLine(lines, i)) {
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
      const allowCollapsed =
        currentSharedGroup !== null &&
        (currentQuestion === null || currentQuestion.subparts.length === 0) &&
        ["cloze", "grammar", "word_bank", "task_reading", "translation"].includes(
          currentSection ? currentSection.section_type : "general",
        );
      const collapsed = allowCollapsed ? parseCollapsedAnswers(m[1]) : [];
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
        /^(?:参考范文|范文)\s*[:：]/.test(stripped) &&
        (!currentQFields.has("answer") ||
          currentQuestion.answers.length === 0 ||
          /^(?:评分(?:要点|标准|细则)|采分点)/.test(currentQuestion.answers[0].trim()))
      ) {
        const essayHead = m[1].trim();
        currentQuestion.answers = essayHead ? [essayHead] : [];
        currentQFields.add("answer");
        answerIsEssay = true;
        if (currentQuestion.span) currentQuestion.span.end = end;
        activeTarget = "answer";
      } else if (
        currentQFields.has("answer") &&
        !m[1].trim() &&
        currentQuestion.answers.length > 0
      ) {
        if (currentQuestion.span) currentQuestion.span.end = end;
        activeTarget = null;
      } else if (
        currentQuestion.qtype === "writing" &&
        !currentQFields.has("answer") &&
        /^(?:评分(?:要点|标准|细则)|采分点)/.test(m[1].trim())
      ) {
        const val = m[1].trim();
        if (!/^(?:评分(?:要点|标准|细则)|采分点)(?:\s*[（(][^）)]*[）)])?\s*$/.test(val)) {
          currentQuestion.rubric.push(stripRubricPrefix(val));
        }
        if (currentQuestion.span) currentQuestion.span.end = end;
        activeTarget = "rubric";
      } else if (
        currentQuestion.subparts.length > 0 &&
        !currentQFields.has("answer") &&
        currentQuestion.subparts[currentQuestion.subparts.length - 1].answers.length === 0 &&
        (hasUpcomingSubpart(lines, i) ||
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
      activeTarget === "answer" &&
      (currentQuestion.qtype === "writing" || answerIsEssay) &&
      !NON_CONTINUATION_LINE_RE.test(stripped)
    ) {
      if (currentQuestion.answers.length > 0) {
        const lastIdx = currentQuestion.answers.length - 1;
        currentQuestion.answers[lastIdx] = `${currentQuestion.answers[lastIdx]}\n${stripped}`;
      } else {
        currentQuestion.answers.push(stripped);
      }
      if (currentQuestion.span) currentQuestion.span.end = end;
      i += 1;
      continue;
    }

    if (
      currentQuestion !== null &&
      activeTarget === "explanation" &&
      !NON_CONTINUATION_LINE_RE.test(stripped)
    ) {
      currentQuestion.explanation = currentQuestion.explanation
        ? `${currentQuestion.explanation}\n${stripped}`
        : stripped;
      if (currentQuestion.span) currentQuestion.span.end = end;
      i += 1;
      continue;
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

  return buildResult(
    rawSource, title, sections, seenQNumbers, parseWarnings, unparsedBlocks,
    subjectId, preset, showBindingLine, sourceId, entry,
    explicitMinutes,
  );
}
