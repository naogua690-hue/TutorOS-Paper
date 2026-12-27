import type { PaperDocument } from "../types.ts";
import {
  ANSWER_RE,
  EXPLANATION_RE,
  GROUP_END_RE,
  PAPER_END_RE,
  QUESTION_RE,
  RUBRIC_RE,
  SECTION_RE,
  SUBPART_RE,
} from "./grammar.ts";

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

export function hasUpcomingAnswerLine(lines: Array<[number, number, string]>, fromIdx: number): boolean {
  let checked = 0;
  for (let k = fromIdx + 1; k < lines.length && checked < 6; k += 1) {
    const s = lines[k][2].trim();
    if (!s) continue;
    checked += 1;
    if (ANSWER_RE.test(s)) return true;
    if (SECTION_RE.test(s) || GROUP_END_RE.test(s) || PAPER_END_RE.test(s)) return false;
  }
  return false;
}

export function hasUpcomingSubpart(lines: Array<[number, number, string]>, fromIdx: number): boolean {
  for (let k = fromIdx + 1; k < lines.length; k += 1) {
    const rawLine = lines[k][2];
    const s = rawLine.trim();
    if (!s) continue;
    // Indented lines immediately following 答案： are multiline answer continuations, never new student subparts.
    if (rawLine.startsWith(" ") || rawLine.startsWith("\t")) return false;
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

export function hasUpcomingNextSubpart(lines: Array<[number, number, string]>, fromIdx: number): boolean {
  for (let k = fromIdx + 1; k < lines.length; k += 1) {
    const rawLine = lines[k][2];
    const s = rawLine.trim();
    if (!s) continue;
    if (rawLine.startsWith(" ") || rawLine.startsWith("\t")) continue;
    if (SUBPART_RE.test(s)) return true;
    if (
      SECTION_RE.test(s) ||
      GROUP_END_RE.test(s) ||
      PAPER_END_RE.test(s) ||
      QUESTION_RE.test(s) ||
      ANSWER_RE.test(s) ||
      EXPLANATION_RE.test(s) ||
      RUBRIC_RE.test(s)
    ) {
      return false;
    }
  }
  return false;
}
