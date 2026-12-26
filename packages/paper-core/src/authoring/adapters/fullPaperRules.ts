import type { PaperSpec } from "../types.ts";

export function fullPaperRules(spec: PaperSpec): string[] {
  if ((spec.fullSectionCount ?? spec.sections.length) < 2) return [];
  if (spec.subject === "english") return [
    "主题隔离硬约束：指定主题限指定范围，词汇、语法各换独立场景，勿重复考点或泄答。填空避开前文原词及同根词。",
    "难度梯度约束：由易到难，基础/中档/拔高默认7:2:1，教师指定优先。",
  ];
  return [
    "[全卷通用] 主题隔离硬约束：教师指定主题仅用于指定范围，其他大题切换情境，避免重复考点、数值关系与题干。" +
      "后题核心答案不得由前题材料直接泄露。",
    "[全卷通用] 难度梯度约束：整卷由易到难，基础、中档、拔高默认约 70%、20%、10%，教师指定难度优先。",
  ];
}
