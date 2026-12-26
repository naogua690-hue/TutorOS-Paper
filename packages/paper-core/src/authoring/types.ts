/**
 * Platform-agnostic Authoring Engine v1.1 types.
 * Strictly zero DOM, zero Node, zero Capacitor imports.
 *
 * Four-object separation:
 * - RegionSpecV2:      long-term reusable regional/custom exam template
 * - PaperSpec:         immutable per-run authoring snapshot (no prompts, no runtime state)
 * - GenerationSession: per-task batch progress & repair history
 * - RepairRequest:     per-repair target binding & concurrency guard
 * - PaperDocument:     actual questions, answers, media & layout (untouched v1.0 contract)
 */

export type BlueprintSourceStatus =
  | "verified"
  | "custom"
  | "general"
  | "teacher_explicit";

export type AuthoringDifficulty = "基础" | "中等" | "提高";

export type TeachingGoal =
  | "comprehensive_exam"
  | "context_comprehension"
  | "knowledge_discrimination"
  | "error_adaptation"
  | "foundation_remediation"
  | "pre_exam_review"
  | "quick_quiz";

export type ReconcileStatus =
  | "complete"
  | "incomplete_draft"
  | "needs_review"
  | "free_edit";

export type RepairScope = "question" | "group" | "section";

export interface ScopeOverride {
  selectedUnits?: string[];
  extraForbiddenTopics?: string[];
  focusNote?: string;
}

export interface SocialSubjectMix {
  /** Configurable score weight/percentage for History (e.g. 40, 50). Never hardcoded. */
  historyRatio?: number;
  /** Configurable score weight/percentage for Geography (e.g. 20, 30). Never hardcoded. */
  geographyRatio?: number;
  /** Configurable score weight/percentage for Morality & Rule of Law (e.g. 30, 40). Never hardcoded. */
  moralityRatio?: number;
  /** Optional custom per-discipline scope note (e.g. "历史仅考中国近代史前两单元；地理考中国疆域与地形"). */
  scopeNote?: string;
}

export interface PaperSpecScope {
  stage?: "primary" | "junior" | "senior";
  edition?: string;
  units?: string[];
  forbiddenTopics?: string[];
  customForbiddenTopics?: string[];
  focusNote?: string;
  notes?: string[];
  /** Explicit disclaimer for preset scope templates not yet verified item-by-item against official syllabus. */
  templateNote?: string;
  /** Configurable History / Geography / Morality score ratios and scope for Social Studies. */
  socialMix?: SocialSubjectMix;
}

export interface PaperSpecGroup {
  id: string;
  label?: string;
  /** Locked question count for this group; omitted when teacher did not lock count. */
  count?: number;
  /** Equal points per item (mutually exclusive with itemPoints). */
  points?: number;
  /** Unequal points per item, length should match count (mutually exclusive with points). */
  itemPoints?: number[];
  hasPassage?: boolean;
  wordBankSize?: number;
  requirements?: string[];
}

export interface PaperSpecSection {
  id: string;
  type: string;
  title?: string;
  requirements?: string[];
  groups: PaperSpecGroup[];
}

export interface PaperSpecBlueprintRef {
  id: string;
  name: string;
  status: BlueprintSourceStatus;
  applicableYear?: string;
  templateNote?: string;
}

export interface PaperSpec {
  fullSectionCount?: number;
  version: 1;
  id: string;
  revision: number;
  subject: string;
  grade?: string;
  mode?: string;
  examType?: string;
  region?: string;
  requirement: string;
  referenceMaterial?: string;
  scope?: PaperSpecScope;
  difficulty?: AuthoringDifficulty;
  targetTotal?: number;
  minutes?: number;
  blueprintSource?: PaperSpecBlueprintRef;
  unresolvedNotes?: string[];
  sections: PaperSpecSection[];
}

export interface RegionSpecBlueprintGroup {
  id: string;
  label?: string;
  count: number;
  points?: number;
  itemPoints?: number[];
  hasPassage?: boolean;
  wordBankSize?: number;
  requirements?: string[];
}

export interface RegionSpecBlueprintSection {
  id: string;
  type: string;
  title: string;
  requirements?: string[];
  groups: RegionSpecBlueprintGroup[];
}

export interface RegionSpecV2 {
  id: string;
  name: string;
  region: string;
  stage?: string;
  subjectId: string;
  grade?: string;
  examType?: string;
  applicableYear?: string;
  source?: string;
  verifiedAt?: string;
  sourceStatus: "verified" | "custom" | "general";
  templateNote?: string;
  edition?: string;
  specText?: string;
  sections: RegionSpecBlueprintSection[];
}

export interface MethodCard {
  id: string;
  version: 1;
  subject: string;
  sectionType: string;
  goals: TeachingGoal[];
  priority: number;
  /** Conditionally skip card when teacher's explicit requirement overrides this method. */
  skipWhenRequirementMatches?: RegExp;
  hardRules?: string[];
  instructions: string[];
  stylePreferences?: string[];
}

export interface ComputedGroupRange {
  groupId: string;
  label?: string;
  count: number | null;
  points: number | null;
  startNo: number | null;
  endNo: number | null;
}

export interface ComputedSectionSummary {
  sectionId: string;
  type: string;
  title: string;
  count: number | null;
  points: number | null;
  startNo: number | null;
  endNo: number | null;
  groups: ComputedGroupRange[];
}

export interface PaperSpecSummary {
  isCompleteSpec: boolean;
  totalQuestions: number | null;
  totalPoints: number | null;
  targetTotalConflict: string | null;
  sections: ComputedSectionSummary[];
}

export interface AuthoringInput {
  specId?: string;
  revision?: number;
  subjectId: string;
  grade?: string;
  region?: string;
  edition?: string;
  mode?: string;
  examType?: string;
  difficulty?: AuthoringDifficulty;
  requirement: string;
  referenceMaterial?: string;
  units?: string[];
  /** Optional teacher fine-tuning overrides (L3): selected units, extra forbidden topics, and focus note. */
  scopeOverride?: ScopeOverride;
  /** Optional configurable History/Geography/Morality score ratios and scope for Social Studies. */
  socialMix?: SocialSubjectMix;
  targetTotal?: number;
  /** Optional explicit exam duration in minutes (1..600); takes precedence over text extraction. */
  minutes?: number;
  /** Teacher-confirmed explicit sections (highest precedence). */
  explicitSections?: PaperSpecSection[];
  /** Custom or user-saved RegionSpecV2 cards (second precedence). */
  customBlueprints?: RegionSpecV2[];
  /** Optional explicit blueprint ID selected by the teacher. */
  selectedBlueprintId?: string;
}

export type TaskTier = "light" | "strong_reasoning";

export interface TaskTierInfo {
  tier: TaskTier;
  label: string;
  shortReason: string;
  externalHint: string;
  apiHint: string;
  disclaimer: string;
}

export interface QualityAdvisory {
  id: string;
  code:
    | "choice_streak"
    | "suspected_out_of_scope"
    | "essay_word_count"
    | "essay_scaffold_missing"
    | "cross_question_answer_leak"
    | "missing_diagram"
    | "missing_table"
    | "option_conflict";
  level: "info" | "warning";
  sectionId?: string;
  questionId?: string;
  questionNo?: number;
  message: string;
}

export interface AuthoringPromptBundle {
  spec: PaperSpec;
  summary: PaperSpecSummary;
  methods: MethodCard[];
  taskTier: TaskTierInfo;
  externalPrompt: string;
  apiPrompt: string;
}

export type ReconcileIssueKind =
  | "format_fixable"
  | "structural_shortage"
  | "structural_overflow"
  | "score_mismatch"
  | "passage_blank_mismatch"
  | "numbering_anomaly"
  | "writing_split_error"
  | "missing_diagram"
  | "missing_table"
  | "option_conflict"
  | "needs_teacher_check";

export interface ReconcileIssue {
  id: string;
  kind: ReconcileIssueKind;
  severity?: "P0" | "P1";
  sectionId?: string;
  groupId?: string;
  questionId?: string;
  questionNo?: number;
  sectionTitle?: string;
  expectedCount?: number;
  actualCount?: number;
  expectedPoints?: number;
  actualPoints?: number;
  recommendedScope?: RepairScope;
  canLocalFix?: boolean;
  message: string;
}

export interface ReconcileResult {
  status: ReconcileStatus;
  specId?: string;
  specRevision?: number;
  expectedQuestions: number | null;
  actualQuestions: number;
  expectedPoints: number | null;
  actualPoints: number;
  issues: ReconcileIssue[];
  advisories?: QualityAdvisory[];
  unreadyQuestionIds?: string[];
  attributionHint?: string;
}

export interface RepairRequest {
  id: string;
  specId: string;
  specRevision: number;
  documentUpdatedAt?: string;
  scope: RepairScope;
  targetSectionId: string;
  targetGroupId?: string;
  targetQuestionId?: string;
  reason: string;
  teacherNote?: string;
  createdAt: string;
}

export interface BatchChunkPlan {
  batchIndex: number;
  totalBatches: number;
  label: string;
  sectionIds: string[];
  startNo: number;
  endNo: number;
  expectedQuestions: number;
  expectedPoints: number;
}

export interface GenerationSession {
  id: string;
  specId: string;
  specRevision: number;
  batches: BatchChunkPlan[];
  completedBatchIndices: number[];
  repairs: RepairRequest[];
}
