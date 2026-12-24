import { getSectionTypeLabel, getSubjectLabel } from "../../constants.ts";
import type { MethodCard, PaperSpec, PaperSpecSummary } from "../types.ts";

function cleanTypeLabel(type: string): string {
  return getSectionTypeLabel(type).replace(/\s*\([^)]+\)\s*$/, "");
}

/**
 * Render the API-path user prompt directly from the exact same PaperSpec + MethodCards
 * as external.ts — zero string-stripping hacks and zero duplicate legacy rules.
 * Pairs with backend/structured.py's slimmed-down SYSTEM_BASE_V2 (role + JSON + diagram protocol).
 */
export function renderApiPrompt(
  spec: PaperSpec,
  summary: PaperSpecSummary,
  methods: MethodCard[],
): string {
  const parts: string[] = [];

  const lockLines: string[] = ["【一、本次命题规格】"];
  const metaParts: string[] = [];
  if (spec.subject && spec.subject !== "general") {
    metaParts.push(`学科：${getSubjectLabel(spec.subject)}`);
  }
  if (spec.grade) metaParts.push(`年级：${spec.grade}`);
  if (spec.region) metaParts.push(`地区：${spec.region}`);
  if (spec.scope?.edition) metaParts.push(`教材：${spec.scope.edition}`);
  if (spec.mode) metaParts.push(`模式：${spec.mode}`);
  if (spec.difficulty) metaParts.push(`难度：${spec.difficulty}`);
  if (metaParts.length) lockLines.push(metaParts.join(" ｜ "));

  if (spec.scope?.units?.length) lockLines.push(`考查单元：${spec.scope.units.join("、")}`);
  if (spec.scope?.notes?.length) {
    for (const note of spec.scope.notes) lockLines.push(`学段边界：${note}`);
  }
  if (spec.scope?.forbiddenTopics?.length) {
    lockLines.push(`严禁超纲语法/知识点：${spec.scope.forbiddenTopics.join("、")}`);
  }
  if (spec.referenceMaterial) {
    lockLines.push("【参考原题 / 素材】\n" + spec.referenceMaterial);
  }
  if (spec.requirement) {
    lockLines.push(`【本次教师原话（最高优先）】${spec.requirement}`);
  }
  parts.push(lockLines.join("\n"));

  if (spec.sections.length > 0) {
    const bpLines: string[] = ["【二、锁定卷面结构（必须逐项出齐）】"];
    if (summary.totalQuestions !== null || summary.totalPoints !== null) {
      bpLines.push(
        `目标总量：${summary.totalQuestions ?? "未定"} 小题，${summary.totalPoints ?? "未定"} 分`,
      );
    }
    for (let i = 0; i < spec.sections.length; i++) {
      const sec = spec.sections[i];
      const secSum = summary.sections[i];
      bpLines.push(
        `${i + 1}. ${secSum.title} | type=${sec.type}（${cleanTypeLabel(sec.type)}）| 共 ${secSum.count ?? "按需"} 小题 | 共 ${secSum.points ?? "按需"} 分`,
      );
      if (sec.requirements?.length) {
        bpLines.push(`   大题要求：${sec.requirements.join("；")}`);
      }
      for (let gIdx = 0; gIdx < sec.groups.length; gIdx++) {
        const grp = sec.groups[gIdx];
        const gPts = grp.itemPoints?.length
          ? `分值 [${grp.itemPoints.join(", ")}]`
          : typeof grp.points === "number"
            ? `每题 ${grp.points} 分`
            : "";
        const gDesc = [
          grp.label || `题组${gIdx + 1}`,
          grp.count ? `${grp.count} 题` : "",
          gPts,
          grp.wordBankSize ? `备选词库 ${grp.wordBankSize} 词` : "",
          grp.hasPassage ? "独立连贯短文（passage）" : "",
          grp.requirements?.length ? `要求：${grp.requirements.join("；")}` : "",
        ]
          .filter(Boolean)
          .join("，");
        bpLines.push(`   - ${gDesc}`);
      }
    }
    parts.push(bpLines.join("\n"));
  }

  const hardRules: string[] = [];
  const methodInstructions: string[] = [];
  for (const card of methods) {
    if (card.hardRules?.length) hardRules.push(...card.hardRules);
    if (card.instructions?.length) methodInstructions.push(...card.instructions);
  }
  if (hardRules.length || methodInstructions.length) {
    const mLines: string[] = ["【三、本题卷命题硬红线与题型方法】"];
    if (hardRules.length) {
      mLines.push("硬红线：");
      hardRules.forEach((r, idx) => mLines.push(`${idx + 1}. ${r}`));
    }
    if (methodInstructions.length) {
      mLines.push("题型命题方法：");
      methodInstructions.forEach((inst) => mLines.push(`- ${inst}`));
    }
    parts.push(mLines.join("\n"));
  }

  return parts.join("\n\n");
}
