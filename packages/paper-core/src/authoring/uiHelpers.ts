import { renderApiPrompt } from "./adapters/api.ts";
import { renderExternalPrompt } from "./adapters/external.ts";
import { summarizePaperSpec } from "./compileSpec.ts";
import { resolveMethods } from "./resolveMethods.ts";
import { computeTaskTier } from "./tier.ts";
import type { PaperDocument, Question } from "../types.ts";
import type {
  AuthoringPromptBundle,
  BlueprintSourceStatus,
  ComputedSectionSummary,
  PaperSpec,
  ReconcileStatus,
} from "./types.ts";

export const BLUEPRINT_SOURCE_LABELS: Record<BlueprintSourceStatus, string> = {
  verified: "已核实",
  custom: "自定义",
  general: "通用建议",
  teacher_explicit: "教师指定",
};

export const RECONCILE_STATUS_LABELS: Record<ReconcileStatus, string> = {
  complete: "结构完整",
  incomplete_draft: "未完成草稿",
  needs_review: "待教师核对",
  free_edit: "自由编辑",
};

export function formatBlueprintChipLabel(sec: ComputedSectionSummary): string {
  const shortTitle = sec.title
    .replace(/理解$/, "")
    .replace(/填空$/, "")
    .replace(/\s*\([^)]+\)\s*$/, "")
    .trim();
  const countPart = sec.count !== null ? `${sec.count}题` : "";
  const ptsPart = sec.points !== null ? `${sec.points}分` : "";
  const meta = [countPart, ptsPart].filter(Boolean).join("/");
  return meta ? `${shortTitle} ${meta}` : shortTitle;
}

/**
 * Derive an updated AuthoringPromptBundle when a teacher toggles off specific sections
 * from the blueprint preview strip. Keeps all original metadata and recalculates
 * totals, numbering, method cards, and both prompts cleanly.
 */
export function applySectionExclusions(
  base: AuthoringPromptBundle,
  excludedSectionIds: readonly string[],
): AuthoringPromptBundle {
  if (!excludedSectionIds.length || !base.spec.sections.length) {
    return base;
  }
  const excluded = new Set(excludedSectionIds);
  const nextSections = base.spec.sections.filter((sec) => !excluded.has(sec.id));
  if (nextSections.length === base.spec.sections.length) {
    return base;
  }
  const nextSpec: PaperSpec = {
    ...base.spec,
    revision: base.spec.revision + 1,
    sections: nextSections,
    ...(base.spec.blueprintSource
      ? {
          blueprintSource: {
            ...base.spec.blueprintSource,
            status: nextSections.length > 0 ? "teacher_explicit" : base.spec.blueprintSource.status,
            name: base.spec.blueprintSource.name.endsWith("（已调整）")
              ? base.spec.blueprintSource.name
              : `${base.spec.blueprintSource.name}（已调整）`,
          },
        }
      : {}),
  };
  const nextSummary = summarizePaperSpec(nextSpec);
  const nextMethods = resolveMethods(nextSpec);
  return {
    spec: nextSpec,
    summary: nextSummary,
    methods: nextMethods,
    taskTier: computeTaskTier(nextSpec, nextSummary),
    externalPrompt: renderExternalPrompt(nextSpec, nextSummary, nextMethods),
    apiPrompt: renderApiPrompt(nextSpec, nextSummary, nextMethods),
  };
}

/**
 * Safely and idempotently convert an unnumbered writing section (with its text sitting
 * in unparsed_blocks or student_direction) into a formal Question inside that section.
 * Never alters other sections or deletes unrelated unparsed blocks.
 */
export function fixUnnumberedWritingLocally(
  doc: PaperDocument,
  sectionId: string,
  expectedPoints?: number,
): { doc: PaperDocument; changed: boolean } {
  const secIdx = doc.sections.findIndex((s) => s.id === sectionId);
  if (secIdx < 0) return { doc, changed: false };
  const sec = doc.sections[secIdx];
  const existingCount = sec.groups.reduce((sum, g) => sum + g.questions.length, 0);
  if (existingCount > 0) return { doc, changed: false };

  const allUnparsed = doc.unparsed_blocks ?? [];
  const consumedIndices = new Set<number>();
  const rubrics: string[] = [];
  const answers: string[] = [];
  const extraStemLines: string[] = [];
  let explanation = "";

  // Collect trailing unparsed blocks tied to this writing section (or appearing after its id)
  let inWritingArea = false;
  for (let i = 0; i < allUnparsed.length; i++) {
    const blk = allUnparsed[i];
    if (blk.after_id === sec.id) inWritingArea = true;
    if (!inWritingArea && !(sec.section_type === "writing" && secIdx === doc.sections.length - 1)) {
      continue;
    }
    const raw = (blk.raw || "").trim();
    if (!raw || raw === "试卷结束" || raw.startsWith("提示：")) continue;

    const lines = raw.split(/\r?\n/);
    let matchedAnyField = false;
    for (const line of lines) {
      const t = line.trim();
      if (!t) continue;
      if (/^(?:评分(?:标准|要点|细则)?|采分点)\s*[:：]/.test(t)) {
        const val = t.replace(/^(?:评分(?:标准|要点|细则)?|采分点)\s*[:：]\s*/, "").trim();
        if (val) {
          rubrics.push(
            ...val
              .split(/[；;]/)
              .map((s) => s.trim())
              .filter(Boolean),
          );
        }
        matchedAnyField = true;
      } else if (/^答案\s*[:：]/.test(t)) {
        const val = t.replace(/^答案\s*[:：]\s*/, "").trim();
        if (val) answers.push(val);
        matchedAnyField = true;
      } else if (/^解析\s*[:：]/.test(t)) {
        const val = t.replace(/^解析\s*[:：]\s*/, "").trim();
        explanation = explanation ? `${explanation}\n${val}` : val;
        matchedAnyField = true;
      } else if (inWritingArea && !/^(?:大题|标题|材料|说明)\s*[:：]/.test(t)) {
        extraStemLines.push(t);
        matchedAnyField = true;
      }
    }
    if (matchedAnyField) {
      consumedIndices.add(i);
    }
  }

  const stemText = [sec.student_direction.trim(), ...extraStemLines].filter(Boolean).join("\n").trim();
  if (!stemText && !answers.length && !rubrics.length) {
    return { doc, changed: false };
  }

  const pts =
    typeof expectedPoints === "number" && expectedPoints > 0
      ? expectedPoints
      : typeof sec.score_each === "number" && sec.score_each > 0
        ? sec.score_each
        : 20;

  const newQuestion: Question = {
    id: `${sec.id}_q_auto_1`,
    qtype: "writing",
    stem: stemText || "请根据题目要求完成书面表达。",
    options: [],
    answers: answers.length ? answers : [],
    explanation,
    points_value: pts,
    subparts: [],
    rubric: rubrics,
    media: [],
    answer_lines: 10,
  };

  const nextGroups =
    sec.groups.length > 0
      ? sec.groups.map((g, gi) =>
          gi === 0 ? { ...g, questions: [...g.questions, newQuestion] } : g,
        )
      : [
          {
            id: `${sec.id}_g_auto_1`,
            passage_body: "",
            media: [],
            questions: [newQuestion],
          },
        ];

  const nextSections = doc.sections.map((s, idx) =>
    idx === secIdx ? { ...s, groups: nextGroups } : s,
  );
  const nextUnparsed = allUnparsed.filter((_, idx) => !consumedIndices.has(idx));

  return {
    doc: {
      ...doc,
      sections: nextSections,
      unparsed_blocks: nextUnparsed,
    },
    changed: true,
  };
}
