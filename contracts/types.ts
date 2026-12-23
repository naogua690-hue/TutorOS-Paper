/**
 * Strictly derived from contracts/PaperDocument.schema.json (schema_version "1.0")
 * plus backend API / check / preflight / conflict types.
 * Do not modify contracts/PaperDocument.schema.json.
 */

export type SchemaVersion = "1.0";

export type PrintPreset = "a4_1" | "b4_2";

export interface PrintProfile {
  preset: PrintPreset;
  show_binding_line: boolean;
}

export interface PaperMeta {
  id: string;
  title: string;
  subject_id: string;
  grade?: string;
  minutes?: number;
  print_profile: PrintProfile;
  revision: number;
  version_digest: string;
  updated_at: string;
}

export type SourceEntry = "paste" | "clipboard" | "api" | "manual";

export interface PaperSource {
  id: string;
  entry: SourceEntry;
  raw_source: string;
}

export interface TextSpan {
  source_id: string;
  start: number;
  end: number;
}

export interface UnparsedBlock {
  span: TextSpan;
  raw: string;
  after_id: string | null;
  reason: string;
}

export type OptionKey = "A" | "B" | "C" | "D" | "E" | "F" | "G" | "H";

export interface QuestionOption {
  key: OptionKey;
  text: string;
}

export interface ImageMedia {
  type: "image";
  asset_id: string;
  alt: string;
}

export interface TableMedia {
  type: "table";
  rows: string[][];
}

export type MediaItem = ImageMedia | TableMedia;

export interface QuestionPart {
  id: string;
  stem: string;
  answers: string[];
  points_value?: number;
  media: MediaItem[];
}

export interface Question {
  id: string;
  qtype: string;
  stem: string;
  options: QuestionOption[];
  answers: string[];
  explanation: string;
  points_value?: number;
  subparts: QuestionPart[];
  rubric: string[];
  media: MediaItem[];
  span?: TextSpan;
  answer_lines?: number;
}

export interface QuestionGroup {
  id: string;
  passage_body: string;
  word_bank?: string[];
  task_options?: string[];
  media: MediaItem[];
  questions: Question[];
}

export interface PaperSection {
  id: string;
  title: string;
  section_type: string;
  score_each?: number;
  student_direction: string;
  groups: QuestionGroup[];
}

export interface PaperDocument {
  schema_version: SchemaVersion;
  meta: PaperMeta;
  sources: PaperSource[];
  sections: PaperSection[];
  unparsed_blocks: UnparsedBlock[];
}

export type CheckLevel = "error" | "warning";

export interface CheckIssue {
  level: CheckLevel;
  code: string;
  entity_id: string;
  field: string;
  message: string;
  question_no?: number;
  group_id?: string;
}

export interface PaperChecks {
  ok?: boolean;
  error_count: number;
  warning_count: number;
  issues: CheckIssue[];
}

export interface ParseSummary {
  question_count: number;
  unparsed_count: number;
  missing_answer_count: number;
  original_numbers?: number[];
}

export interface ParseResponse {
  draft: PaperDocument;
  summary: ParseSummary;
  warnings: CheckIssue[];
  checks: PaperChecks;
}

export interface PaperListItem {
  id: string;
  title: string;
  subject_id: string;
  revision: number;
  updated_at: string;
  question_count?: number;
}

export interface PaperResponse {
  document: PaperDocument;
  checks: PaperChecks;
}

export interface RevisionInfo {
  revision: number;
  version_digest: string;
  updated_at: string;
}

export interface RevisionConflictError {
  error_code: "revision_conflict";
  message: string;
  current: PaperDocument;
}

export interface ProfileMismatchError {
  error_code: "profile_mismatch";
  message: string;
  current: PaperDocument;
}

export interface PreflightSkippedItem {
  scope: string;
  entity_id: string;
  original_numbers: number[];
  reasons: string[];
}

export interface PreflightResult {
  can_export: boolean;
  original_question_count: number;
  printable_question_count: number;
  skipped: PreflightSkippedItem[];
  number_map: Record<string, number>;
  original_total_score: number;
  new_total_score: number;
  unparsed_count: number;
  errors: CheckIssue[];
  warnings: CheckIssue[];
}

export interface ExportConfirmationRequiredError {
  error_code: "export_confirmation_required";
  message: string;
  preflight: PreflightResult;
}

export interface ZeroPrintableQuestionsError {
  error_code: "zero_printable_questions";
  message: string;
  preflight?: PreflightResult;
}

export type Audience = "student" | "teacher" | "teacher_quick";
export type ExportFormat = "word" | "pdf";
