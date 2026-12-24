import { getSectionTypeLabel, getSubjectLabel } from "../constants.ts";
import { resolveMethods } from "./resolveMethods.ts";
import type {
  PaperSpec,
  PaperSpecSummary,
  RepairRequest,
  RepairScope,
} from "./types.ts";

const GROUP_DEPENDENT_TYPES = new Set([
  "cloze",
  "word_bank",
  "grammar",
  "task_reading",
]);

export function recommendRepairScope(sectionType: string): {
  recommended: RepairScope;
  warning?: string;
} {
  if (GROUP_DEPENDENT_TYPES.has(sectionType)) {
    return {
      recommended: "group",
      warning: "该题型共用一篇短文或词库，单改一空容易导致词库冲突、多解或上下文不连贯，建议整组重做。",
    };
  }
  if (sectionType === "reading") {
    return {
      recommended: "question",
      warning: "单题重做时会自动附带原短文，确保新题仍在原文中有明确依据。",
    };
  }
  return { recommended: "question" };
}

export function buildRepairPrompt(
  spec: PaperSpec,
  summary: PaperSpecSummary,
  request: RepairRequest,
  options?: {
    passageContext?: string;
    originalStem?: string;
  },
): string {
  const secIdx = spec.sections.findIndex((s) => s.id === request.targetSectionId);
  const specSec = secIdx >= 0 ? spec.sections[secIdx] : undefined;
  const secSum = secIdx >= 0 ? summary.sections[secIdx] : undefined;

  const secTitle = secSum?.title || (specSec ? getSectionTypeLabel(specSec.type) : "目标大题");
  const typeLabel =
    specSec?.type === "writing"
      ? "书面表达"
      : specSec
        ? getSectionTypeLabel(specSec.type).replace(/\s*\([^)]+\)\s*$/, "")
        : "综合";
  const defaultEachPoints =
    specSec?.groups[0]?.points ??
    (secSum?.points && secSum?.count ? Math.round((secSum.points / secSum.count) * 100) / 100 : 1);

  const lines: string[] = [];
  if (request.scope === "question") {
    lines.push(`请只重新命制本卷「${secTitle}」中的指定小题，不要输出其他大题。`);
  } else if (request.scope === "group") {
    lines.push(`请只重新命制本卷「${secTitle}」中的该题组（含完整短文与全部小题），不要输出其他大题。`);
  } else {
    lines.push(`请只重新命制本卷的「${secTitle}」这一大题，不要输出其他大题。`);
  }

  lines.push("");
  const meta: string[] = [];
  if (spec.subject && spec.subject !== "general") meta.push(`学科：${getSubjectLabel(spec.subject)}`);
  if (spec.grade) meta.push(`年级：${spec.grade}`);
  if (spec.scope?.edition) meta.push(`教材：${spec.scope.edition}`);
  if (spec.scope?.units?.length) meta.push(`范围：${spec.scope.units.join("、")}`);
  if (spec.difficulty) meta.push(`难度：${spec.difficulty}`);
  if (meta.length) lines.push(meta.join(" ｜ "));

  if (spec.scope?.forbiddenTopics?.length) {
    lines.push(`严禁超纲语法/知识点：${spec.scope.forbiddenTopics.join("、")}`);
  }

  if (secSum) {
    if (secSum.startNo !== null && secSum.endNo !== null) {
      lines.push(`题号范围：${secSum.startNo}—${secSum.endNo}`);
    }
    if (secSum.count !== null) {
      const ptsInfo = secSum.points !== null ? `，共 ${secSum.points} 分` : "";
      lines.push(`题量与分值：${secSum.count} 小题${ptsInfo}`);
    }
  }

  if (request.reason) lines.push(`重做原因：${request.reason}`);
  if (request.teacherNote?.trim()) lines.push(`教师补充要求：${request.teacherNote.trim()}`);

  if (options?.passageContext?.trim()) {
    lines.push("", "【保留的原短文（基于此文出题，不要改动原文）】", options.passageContext.trim());
  }
  if (options?.originalStem?.trim()) {
    lines.push("", "【原题参考（请替换，不要原样照抄）】", options.originalStem.trim());
  }

  // Attach only the method card(s) relevant to this specific section
  if (specSec) {
    const scopedSpec: PaperSpec = { ...spec, sections: [specSec] };
    const methods = resolveMethods(scopedSpec);
    const rules = methods.flatMap((m) => [...(m.hardRules ?? []), ...m.instructions]);
    if (rules.length) {
      lines.push("", "【本题型命题要求】");
      for (const r of rules) lines.push(`- ${r}`);
    }
  }

  lines.push(
    "",
    "【纯文本输出格式】",
    `直接输出纯文本，不要代码围栏或开场白。首行写「大题：${secTitle} | ${typeLabel} | ${defaultEachPoints}」，下一行写「说明：作答要求」。`,
    "共享短文用「材料：」「材料结束」包裹，题后写「组结束」；每题含全卷连续题号、题干、选项（如有）、答案：、解析：。不要输出其他大题或多余总结。",
  );

  return lines.join("\n");
}

/**
 * Build a combined repair prompt covering all missing/shortage sections at once (1-click batch redo).
 */
export function buildBatchRepairPrompt(
  spec: PaperSpec,
  summary: PaperSpecSummary,
  sectionIds: string[],
): string {
  const uniqueIds = Array.from(new Set(sectionIds));
  const blocks = uniqueIds.map((secId, idx) => {
    const req: RepairRequest = {
      id: `batch_rep_${idx + 1}`,
      specId: spec.id,
      specRevision: spec.revision,
      scope: "section",
      targetSectionId: secId,
      reason: "补齐本卷缺失或题量不足的大题",
      createdAt: new Date().toISOString(),
    };
    return buildRepairPrompt(spec, summary, req);
  });
  return [
    `请一次性补全本卷以下 ${uniqueIds.length} 个缺失或题量不足的大题，严格按顺序与题号范围输出，不要重复输出已完好的其他大题。`,
    "",
    blocks.join("\n\n==========\n\n"),
    "",
    "全部补齐后，单独另起一行输出：试卷结束",
  ].join("\n");
}
