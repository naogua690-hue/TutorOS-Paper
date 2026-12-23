/**
 * Shared business core types for TutorOS Paper (Windows / Android / iOS).
 * Strictly platform-agnostic: zero DOM, zero Node, zero Capacitor imports.
 */

export * from "../../../contracts/types.ts";

import type {
  Audience,
  PaperDocument,
  PaperSection,
  Question,
  QuestionGroup,
} from "../../../contracts/types.ts";

export interface NumberedQuestionRef {
  globalNo: number;
  sectionIndex: number;
  groupIndex: number;
  questionIndex: number;
  sectionId: string;
  groupId: string;
  questionId: string;
  score: number;
  sectionTitle: string;
  sectionType: string;
  question: Question;
}

export interface SectionSummary {
  sectionId: string;
  sectionIndex: number;
  displayNumeral: string;
  cleanTitle: string;
  displayHeading: string;
  questionCount: number;
  totalScore: number;
  firstQuestionNo: number | null;
  lastQuestionNo: number | null;
}

export interface NumberingSummary {
  questionCount: number;
  totalScore: number;
  questionNoById: Record<string, number>;
  questions: NumberedQuestionRef[];
  sections: SectionSummary[];
}

export interface HistoryState<T = PaperDocument> {
  past: T[];
  present: T;
  future: T[];
  maxDepth: number;
}

export interface FilteredQuestion {
  id: string;
  qtype: string;
  stem: string;
  options: Question["options"];
  points_value?: number;
  subparts: Array<{
    id: string;
    stem: string;
    points_value?: number;
    media: Question["media"];
    answers?: string[];
  }>;
  media: Question["media"];
  answer_lines?: number;
  answers?: string[];
  explanation?: string;
  rubric?: string[];
}

export interface FilteredGroup {
  id: string;
  passage_body: string;
  word_bank?: string[];
  task_options?: string[];
  media: QuestionGroup["media"];
  questions: FilteredQuestion[];
}

export interface FilteredSection {
  id: string;
  title: string;
  clean_title: string;
  display_heading: string;
  section_type: string;
  score_each?: number;
  student_direction: string;
  groups: FilteredGroup[];
}

export interface FilteredPaperSnapshot {
  schema_version: "1.0";
  audience: Audience;
  meta: PaperDocument["meta"];
  total_score: number;
  question_count: number;
  sections: FilteredSection[];
}

export type AiPromptMode = "single" | "blueprint" | "adapt";

export interface AiPromptSectionSpec {
  sectionType: string;
  count: number;
  scoreEach?: number;
  title?: string;
}

export interface AiPromptOptions {
  mode?: AiPromptMode;
  subjectId: string;
  grade?: string;
  topic: string;
  sectionType?: string;
  questionCount?: number;
  difficulty?: "基础" | "中等" | "提高";
  sections?: AiPromptSectionSpec[];
  referenceMaterial?: string;
  extraRequirements?: string;
}

export interface OutlineNode {
  section: PaperSection;
  summary: SectionSummary;
}
