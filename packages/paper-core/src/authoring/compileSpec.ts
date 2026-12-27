import { getSectionTypeLabel } from "../constants.ts";
import { extractDurationMinutes } from "../paperDisplay.ts";
import { resolveJuniorHighScope } from "./data/scopes/juniorHigh.ts";
import {
  resolveEducationStage,
  resolveStageCeiling,
  STAGE_LABELS,
  type EducationStage,
} from "./data/scopes/stages.ts";
import { normalizeAuthoringSubject, resolveBlueprint } from "./resolveBlueprint.ts";
import type {
  AuthoringInput,
  ComputedGroupRange,
  ComputedSectionSummary,
  PaperSpec,
  PaperSpecGroup,
  PaperSpecScope,
  PaperSpecSummary,
  SocialSubjectMix,
} from "./types.ts";

export interface DefaultScopeInfo {
  stage: EducationStage;
  stageLabel: string;
  source: "grade_card" | "stage_ceiling";
  units: string[];
  forbiddenTopics: string[];
  notes: string[];
  templateNote?: string;
}

/**
 * Resolve default curriculum scope for UI inspection & spec compilation:
 * - L2: fine-grained junior-high semester card (units + notes + forbiddenTopics)
 * - L1: universal primary (1-6) / junior (7-9) / senior (10-12) stage hard ceiling when L2 is absent
 */
export function resolveDefaultScope(
  subjectId?: string,
  grade?: string,
  requirement?: string,
): DefaultScopeInfo | null {
  const stage = resolveEducationStage(grade, requirement);
  const gradeScope = stage === "primary" || stage === "senior"
    ? null : resolveJuniorHighScope(subjectId, grade, requirement);
  if (gradeScope) {
    return {
      stage: "junior",
      stageLabel: STAGE_LABELS.junior,
      source: "grade_card",
      units: gradeScope.units ? [...gradeScope.units] : [],
      forbiddenTopics: [...gradeScope.forbiddenTopics],
      notes: [...gradeScope.notes],
      ...(gradeScope.templateNote ? { templateNote: gradeScope.templateNote } : {}),
    };
  }
  const ceiling = resolveStageCeiling(subjectId, grade, requirement);
  if (ceiling) {
    return {
      stage: ceiling.stage,
      stageLabel: ceiling.stageLabel,
      source: "stage_ceiling",
      units: [],
      forbiddenTopics: [...ceiling.forbiddenTopics],
      notes: [...ceiling.notes],
    };
  }
  return null;
}

function dedupeStrings(items: string[]): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  for (const raw of items) {
    const val = raw.trim();
    if (!val || seen.has(val)) continue;
    seen.add(val);
    out.push(val);
  }
  return out;
}

function cleanSectionTitle(type: string, title?: string): string {
  if (title && title.trim()) return title.trim();
  return getSectionTypeLabel(type).replace(/\s*\([^)]+\)\s*$/, "");
}

function roundScore(val: number): number {
  return Math.round(val * 100) / 100;
}

function groupPoints(g: PaperSpecGroup): number | null {
  if (Array.isArray(g.itemPoints) && g.itemPoints.length > 0) {
    return roundScore(g.itemPoints.reduce((a, b) => a + b, 0));
  }
  if (typeof g.count === "number" && typeof g.points === "number") {
    return roundScore(g.count * g.points);
  }
  return null;
}

function groupCount(g: PaperSpecGroup): number | null {
  if (typeof g.count === "number" && g.count > 0) return g.count;
  if (Array.isArray(g.itemPoints) && g.itemPoints.length > 0) return g.itemPoints.length;
  return null;
}

/**
 * Derive 3-layer curriculum scope guardrails without copying Zhongkao/Gaokao difficulty:
 * - L1: Universal primary (1-6) / junior (7-9) / senior (10-12) stage hard ceiling
 * - L2: Fine-grained junior-high 5-subject semester cards (7a-9b)
 * - L3: Teacher scopeOverride (selectedUnits, extraForbiddenTopics, focusNote)
 */
function extractSocialMixFromRequirement(requirement?: string): SocialSubjectMix | undefined {
  const req = (requirement || "").trim();
  if (!req) return undefined;
  const parsePct = (re: RegExp): number | undefined => {
    const m = re.exec(req);
    if (!m) return undefined;
    const n = Number(m[1]);
    return Number.isFinite(n) && n >= 0 && n <= 100 ? n : undefined;
  };
  const historyRatio = parsePct(/历史\s*(?:占|约|比例)?\s*(\d{1,3})\s*(?:%|分)/);
  const geographyRatio = parsePct(/地理\s*(?:占|约|比例)?\s*(\d{1,3})\s*(?:%|分)/);
  const moralityRatio = parsePct(/(?:道法|道德与法治|法治)\s*(?:占|约|比例)?\s*(\d{1,3})\s*(?:%|分)/);
  if (historyRatio === undefined && geographyRatio === undefined && moralityRatio === undefined) {
    return undefined;
  }
  return {
    ...(historyRatio !== undefined ? { historyRatio } : {}),
    ...(geographyRatio !== undefined ? { geographyRatio } : {}),
    ...(moralityRatio !== undefined ? { moralityRatio } : {}),
  };
}

function buildScope(input: AuthoringInput): PaperSpecScope | undefined {
  const scope: PaperSpecScope = {};
  if (input.edition?.trim()) scope.edition = input.edition.trim();

  const scopeContext = [input.requirement, input.edition].filter(Boolean).join(" ");
  const defaultScope = resolveDefaultScope(input.subjectId, input.grade, scopeContext);
  const stage = defaultScope?.stage ?? resolveEducationStage(input.grade, scopeContext);
  if (stage) scope.stage = stage;

  const override = input.scopeOverride;
  const overrideUnits = dedupeStrings(override?.selectedUnits ?? []);
  const explicitUnits = dedupeStrings(input.units ?? []);

  if (overrideUnits.length > 0) {
    scope.units = overrideUnits;
  } else if (explicitUnits.length > 0) {
    scope.units = explicitUnits;
  } else if (defaultScope?.units.length) {
    scope.units = [...defaultScope.units];
  }

  const extraForbidden = dedupeStrings(override?.extraForbiddenTopics ?? []);
  const mergedForbidden = dedupeStrings([
    ...(defaultScope?.forbiddenTopics ?? []),
    ...extraForbidden,
  ]);
  if (mergedForbidden.length > 0) {
    scope.forbiddenTopics = mergedForbidden;
  }
  if (extraForbidden.length > 0) {
    scope.customForbiddenTopics = extraForbidden;
  }

  const focusNote = (override?.focusNote || "").trim();
  if (focusNote) {
    scope.focusNote = focusNote;
  }

  if (defaultScope?.notes.length) {
    scope.notes = [...defaultScope.notes];
  }

  if (defaultScope?.templateNote) {
    scope.templateNote = defaultScope.templateNote;
  }

  if (normalizeAuthoringSubject(input.subjectId) === "social") {
    const parsedFromReq = extractSocialMixFromRequirement(input.requirement);
    const mergedMix: SocialSubjectMix = {
      ...(parsedFromReq ?? {}),
      ...(input.socialMix ?? {}),
    };
    const hasMix =
      typeof mergedMix.historyRatio === "number" ||
      typeof mergedMix.geographyRatio === "number" ||
      typeof mergedMix.moralityRatio === "number" ||
      Boolean(mergedMix.scopeNote?.trim());
    if (hasMix) {
      scope.socialMix = {
        ...(typeof mergedMix.historyRatio === "number" ? { historyRatio: mergedMix.historyRatio } : {}),
        ...(typeof mergedMix.geographyRatio === "number" ? { geographyRatio: mergedMix.geographyRatio } : {}),
        ...(typeof mergedMix.moralityRatio === "number" ? { moralityRatio: mergedMix.moralityRatio } : {}),
        ...(mergedMix.scopeNote?.trim() ? { scopeNote: mergedMix.scopeNote.trim() } : {}),
      };
    }
  }

  return Object.keys(scope).length > 0 ? scope : undefined;
}

export function summarizePaperSpec(spec: PaperSpec): PaperSpecSummary {
  if (!spec.sections.length) {
    return {
      isCompleteSpec: false,
      totalQuestions: null,
      totalPoints: null,
      targetTotalConflict: null,
      sections: [],
    };
  }

  let runningNo = 1;
  let allCountsKnown = true;
  let allPointsKnown = true;
  let totalQ = 0;
  let totalPts = 0;
  const computedSections: ComputedSectionSummary[] = [];

  for (const sec of spec.sections) {
    let secQ = 0;
    let secPts = 0;
    let secCountKnown = sec.groups.length > 0;
    let secPointsKnown = sec.groups.length > 0;
    let secStart: number | null = null;
    let secEnd: number | null = null;
    const computedGroups: ComputedGroupRange[] = [];

    for (const grp of sec.groups) {
      const c = groupCount(grp);
      const p = groupPoints(grp);
      if (c === null) {
        secCountKnown = false;
        allCountsKnown = false;
      }
      if (p === null) {
        secPointsKnown = false;
        allPointsKnown = false;
      }

      let gStart: number | null = null;
      let gEnd: number | null = null;
      if (allCountsKnown && c !== null) {
        gStart = runningNo;
        gEnd = runningNo + c - 1;
        runningNo += c;
        if (secStart === null) secStart = gStart;
        secEnd = gEnd;
      }
      if (c !== null) secQ += c;
      if (p !== null) secPts = roundScore(secPts + p);

      computedGroups.push({
        groupId: grp.id,
        ...(grp.label ? { label: grp.label } : {}),
        count: c,
        points: p,
        startNo: gStart,
        endNo: gEnd,
      });
    }

    if (secCountKnown) totalQ += secQ;
    if (secPointsKnown) totalPts = roundScore(totalPts + secPts);

    computedSections.push({
      sectionId: sec.id,
      type: sec.type,
      title: cleanSectionTitle(sec.type, sec.title),
      count: secCountKnown ? secQ : null,
      points: secPointsKnown ? secPts : null,
      startNo: secStart,
      endNo: secEnd,
      groups: computedGroups,
    });
  }

  let targetTotalConflict: string | null = null;
  if (
    typeof spec.targetTotal === "number" &&
    allPointsKnown &&
    Math.abs(spec.targetTotal - totalPts) > 0.01
  ) {
    targetTotalConflict = `教师指定总分 ${spec.targetTotal} 分，但当前各大题分值合计为 ${totalPts} 分，请先调整后再生成。`;
  }

  return {
    isCompleteSpec: allCountsKnown && allPointsKnown,
    totalQuestions: allCountsKnown ? totalQ : null,
    totalPoints: allPointsKnown ? totalPts : null,
    targetTotalConflict,
    sections: computedSections,
  };
}

export function compilePaperSpec(input: AuthoringInput): {
  spec: PaperSpec;
  summary: PaperSpecSummary;
} {
  const req = input.requirement || "";
  // Only infer an unqualified paper score, never "每题5分" or "作文20分".
  const score = req.match(/(?:总分|满分|合计|全卷|共)\s*(?:为|是|[:：])?\s*(\d+)\s*分(?!钟)/)
    ?? req.match(/(?:^|[\s，,。；、]|试卷|卷|数学|英语|语文|科学|物理|社会)(\d{2,3})\s*分(?!钟)/);
  const targetTotal = input.targetTotal ?? Number(score?.[1] ?? 0);
  const explicitMinutes =
    typeof input.minutes === "number" &&
    Number.isInteger(input.minutes) &&
    input.minutes >= 1 &&
    input.minutes <= 600
      ? input.minutes
      : undefined;
  const minutes = explicitMinutes ?? extractDurationMinutes(req);
  const resolved = resolveBlueprint(input);
  const scope = buildScope(input);

  const spec: PaperSpec = {
    version: 1,
    id: input.specId?.trim() || "spec_v1",
    revision: input.revision && input.revision >= 1 ? input.revision : 1,
    subject: (input.subjectId || "general").trim() || "general",
    ...(input.grade?.trim() ? { grade: input.grade.trim() } : {}),
    ...(input.mode?.trim() ? { mode: input.mode.trim() } : {}),
    ...(input.examType?.trim() ? { examType: input.examType.trim() } : {}),
    ...(input.region?.trim() ? { region: input.region.trim() } : {}),
    requirement: (input.requirement || "").trim(),
    ...(input.referenceMaterial?.trim()
      ? { referenceMaterial: input.referenceMaterial.trim() }
      : {}),
    ...(scope ? { scope } : {}),
    ...(input.difficulty ? { difficulty: input.difficulty } : {}),
    ...(targetTotal > 0
      ? { targetTotal }
      : {}),
    ...(minutes !== undefined ? { minutes } : {}),
    ...(resolved.blueprintSource ? { blueprintSource: resolved.blueprintSource } : {}),
    ...(resolved.unresolvedNotes.length ? { unresolvedNotes: resolved.unresolvedNotes } : {}),
    sections: resolved.sections,
  };

  const summary = summarizePaperSpec(spec);
  if (spec.blueprintSource?.status === "verified" && !input.selectedBlueprintId) {
    const count = req.match(/(?:共|合计|总计|题量|全卷|^|[，,。；、])\s*(\d+)\s*(?:道|小题|题)/);
    const remaining = count ? req.replace(count[0], "") : req;
    const ambiguous = /(?:\d+|[一二两三四五六七八九十]+)\s*(?:篇|道|题|空)/.test(remaining);
    if (ambiguous || (count && Number(count[1]) !== summary.totalQuestions)) {
      spec.unresolvedNotes = ["教师指定题量与模板不一致或无法自动映射，已解除模板，请核对题量。"];
      delete spec.blueprintSource;
      spec.sections = [];
      return { spec, summary: summarizePaperSpec(spec) };
    }
  }
  return {
    spec,
    summary,
  };
}
