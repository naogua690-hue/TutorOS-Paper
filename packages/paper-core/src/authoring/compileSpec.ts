import { getSectionTypeLabel } from "../constants.ts";
import { resolveJuniorHighScope } from "./data/scopes/juniorHigh.ts";
import { resolveBlueprint } from "./resolveBlueprint.ts";
import type {
  AuthoringInput,
  ComputedGroupRange,
  ComputedSectionSummary,
  PaperSpec,
  PaperSpecGroup,
  PaperSpecScope,
  PaperSpecSummary,
} from "./types.ts";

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
 * Derive grade-appropriate scope guardrails without copying Zhongkao difficulty.
 * Covers all 5 core junior-high subjects (english, math, science/zj_science, chinese, social/zj_social)
 * across grades 7a–9b with explicit learned units/boundary notes and forbidden out-of-scope topics.
 */
function buildScope(input: AuthoringInput): PaperSpecScope | undefined {
  const scope: PaperSpecScope = {};
  if (input.edition?.trim()) scope.edition = input.edition.trim();
  const explicitUnits = input.units?.map((u) => u.trim()).filter(Boolean) ?? [];
  if (explicitUnits.length > 0) scope.units = explicitUnits;

  const gradeScope = resolveJuniorHighScope(input.subjectId, input.grade, input.requirement);
  if (gradeScope) {
    if (!scope.units?.length && gradeScope.units?.length) {
      scope.units = gradeScope.units;
    }
    if (gradeScope.forbiddenTopics.length > 0) {
      scope.forbiddenTopics = gradeScope.forbiddenTopics;
    }
    if (gradeScope.notes.length > 0) {
      scope.notes = gradeScope.notes;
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
    ...(typeof input.targetTotal === "number" && input.targetTotal > 0
      ? { targetTotal: input.targetTotal }
      : {}),
    ...(resolved.blueprintSource ? { blueprintSource: resolved.blueprintSource } : {}),
    ...(resolved.unresolvedNotes.length ? { unresolvedNotes: resolved.unresolvedNotes } : {}),
    sections: resolved.sections,
  };

  return {
    spec,
    summary: summarizePaperSpec(spec),
  };
}
