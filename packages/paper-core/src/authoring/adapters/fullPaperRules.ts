import type { PaperSpec } from "../types.ts";

export function fullPaperRules(spec: PaperSpec): string[] {
  if ((spec.fullSectionCount ?? spec.sections.length) < 2) return [];
  const isolation = spec.subject === "english"
    ? "默认用独立场景。独立拼写避开前文目标词及同根词，语法虚词和已给词库可复用。"
    : "避免沿用前题的关键数值关系或已求出的结论，专项复练可换条件考同一概念。";
  return [
    "主题隔离硬约束：遵守教师指定的主题范围，跨题不得泄答。" + isolation,
    "难度梯度约束：服从教师难度，综合卷按整卷递进，单个题组无需凑比例。",
  ];
}
