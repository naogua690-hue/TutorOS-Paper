import { KNOWN_SECTION_TYPES, SECTION_TYPE_ALIASES } from "./grammar.ts";

export function extractWordBankItems(rawItems: string): string[] {
  const text = String(rawItems || "").trim();
  if (!text) return [];
  const rawParts = /[|｜,，、;；\u3000]/.test(text)
    ? text.split(/[|｜,，、;；\u3000]+/)
    : text.split(/\s+/);
  return rawParts
    .map((p) => p.trim().replace(/^(?:[A-Z]|\d{1,2})\s*[.．、)）]\s*/, "").trim())
    .filter(Boolean);
}
export function normalizeSectionType(rawType: string, title: string): [string, boolean] {
  const t = rawType.trim();
  const titleNorm = title.trim();
  // Specific title-based disambiguation when external AI writes generic type like "选择题" or "填空"
  if (/选词填空|方框选词/.test(titleNorm) && (!t || t === "填空" || t === "填空题" || t === "fill")) {
    return ["word_bank", true];
  }
  if (/语法填空|语填/.test(titleNorm) && (!t || t === "填空" || t === "填空题" || t === "fill")) {
    return ["grammar", true];
  }
  if (/任务型阅读|五选四/.test(titleNorm)) {
    return ["task_reading", true];
  }
  if (/完形/.test(titleNorm) && (!t || t === "选择" || t === "选择题" || t === "choice")) {
    return ["cloze", true];
  }
  if (/阅读理解/.test(titleNorm) && (!t || t === "选择" || t === "选择题" || t === "choice")) {
    return ["reading", true];
  }
  if (!t) {
    const mapped = SECTION_TYPE_ALIASES[titleNorm];
    if (mapped) return [mapped, true];
    return ["general", true];
  }
  const lower = t.toLowerCase();
  if (KNOWN_SECTION_TYPES.has(lower)) return [lower, true];
  if (t in SECTION_TYPE_ALIASES) return [SECTION_TYPE_ALIASES[t], true];
  if (lower in SECTION_TYPE_ALIASES) return [SECTION_TYPE_ALIASES[lower], true];
  return [t, false];
}

export function defaultQtype(sectionType: string, hasOptions: boolean): string {
  if (sectionType === "true_false") return "true_false";
  if (hasOptions) return "choice";
  const mapping: Record<string, string> = {
    reading: "choice",
    cloze: "choice",
    choice: "choice",
    true_false: "true_false",
    fill: "fill",
    grammar: "fill",
    word_bank: "fill",
    calculation: "solution",
    solution: "solution",
    short_answer: "short_answer",
    writing: "writing",
    translation: "short_answer",
    task_reading: "task_reading",
  };
  return mapping[sectionType] ?? "short_answer";
}
