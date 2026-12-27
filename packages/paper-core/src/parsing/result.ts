import { gradeFromTitle } from "../constants.ts";
import { extractDurationMinutes } from "../paperDisplay.ts";
import { sourceOffsets } from "../sourceOffsets.ts";
import type { PaperDocument, PaperSection, UnparsedBlock } from "../types.ts";
import type { ParsePasteOptions, ParsePasteResult, ParseWarning } from "./context.ts";

export function buildResult(
  rawSource: string, title: string, sections: PaperSection[], seenQNumbers: number[],
  parseWarnings: ParseWarning[], unparsedBlocks: UnparsedBlock[], subjectId: string,
  preset: "a4_1" | "b4_2", showBindingLine: boolean, sourceId: string,
  entry: NonNullable<ParsePasteOptions["entry"]>,
  explicitMinutes?: number,
): ParsePasteResult {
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
  const inferredMinutes =
    typeof explicitMinutes === "number" && explicitMinutes > 0 && explicitMinutes <= 600
      ? explicitMinutes
      : extractDurationMinutes(headerSlice);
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
