import { getSectionTypeLabel } from "./constants.ts";

export function formatDraftTime(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function gradeForStage(grade: string, grades: readonly string[]) {
  return grades.includes(grade) ? grade : "";
}

export function normalizeGrade(grade: string) {
  const junior = ["初一", "初二", "初三"].indexOf(grade);
  if (junior >= 0) return ["七年级", "八年级", "九年级"][junior];
  return grade.replace(/^[1-9](?=年级)/, digit => "一二三四五六七八九"[Number(digit) - 1]);
}

export function extractDurationMinutes(text: string): number | undefined {
  const src = String(text || "");
  if (!src.trim()) return undefined;
  const kw = "(?:限时|时长|用时|时间|考试时间|考试时长|建议时间|建议时长|建议用时|作答时间|答题时间|控制在)";
  const patterns: Array<{ re: RegExp; kind: "hm" | "h" | "m" }> = [
    { re: new RegExp(`${kw}\\s*[:：]?\\s*(\\d{1,2})\\s*(?:个)?小时\\s*(\\d{1,2})\\s*(?:分钟|分)`, "gi"), kind: "hm" },
    { re: new RegExp(`${kw}\\s*[:：]?\\s*(\\d+(?:\\.\\d+)?)\\s*(?:个)?小时(?!前|后)`, "gi"), kind: "h" },
    { re: new RegExp(`${kw}\\s*[:：]?\\s*(\\d{1,3})\\s*(?:分钟|min(?:utes?)?)`, "gi"), kind: "m" },
    { re: /(\d{1,2})\s*(?:个)?小时\s*(\d{1,2})\s*(?:分钟|分)/gi, kind: "hm" },
    { re: /(\d{1,3})\s*分钟/g, kind: "m" },
    { re: /(\d+(?:\.\d+)?)\s*(?:个)?小时(?!前|后)/gi, kind: "h" },
  ];
  for (const { re, kind } of patterns) {
    const unique = new Set<number>();
    for (const m of src.matchAll(re)) {
      const val =
        kind === "hm"
          ? Number(m[1]) * 60 + Number(m[2])
          : kind === "h"
            ? Math.round(Number(m[1]) * 60)
            : Number(m[1]);
      if (Number.isInteger(val) && val >= 1 && val <= 600) unique.add(val);
    }
    if (unique.size === 1) return [...unique][0];
  }
  return undefined;
}

export function typedConditions(text: string) {
  const grades = new Set((text.match(/[一二三四五六七八九1-9]年级|[初高][一二三]/g) ?? []).map(normalizeGrade));
  const rawTimes = text.match(/(?:限时|时长|用时)?\s*(\d{1,3})\s*分钟/g) ?? [];
  const normTimes = new Set(rawTimes.map((t) => `${t.match(/\d+/)?.[0] ?? ""}分钟`).filter((t) => t !== "分钟"));
  return {
    grade: grades.size === 1 ? [...grades][0] : "",
    duration: normTimes.size === 1 ? [...normTimes][0] : "",
  };
}

export interface UsageInfo {
  tokens?: number | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  usage_known?: boolean;
}

export function formatTokenUsage(usage?: UsageInfo | null): string {
  if (!usage || !usage.usage_known) return "";
  const total =
    typeof usage.tokens === "number" && Number.isFinite(usage.tokens)
      ? usage.tokens
      : typeof usage.prompt_tokens === "number" &&
          typeof usage.completion_tokens === "number" &&
          Number.isFinite(usage.prompt_tokens) &&
          Number.isFinite(usage.completion_tokens)
        ? usage.prompt_tokens + usage.completion_tokens
        : null;
  if (total === null || total < 0) return "";
  return `本次消耗 ${Math.round(total).toLocaleString("en-US")} tokens`;
}

export function humanizeProtocolLine(line: string): string {
  return line.replace(/^(\s*大题\s*[:：][^|\r\n]*\|\s*)([a-z][a-z_]*)(\s*(?:\||$))/i, (_m, prefix, code, suffix) => {
    const label = getSectionTypeLabel(code.toLowerCase());
    if (label === code.toLowerCase()) return _m;
    return `${prefix}${label.replace(/\s*\([^)]+\)\s*$/, "")}${suffix}`;
  });
}

export const audienceNames = { student: "学生卷", teacher: "教师版", teacher_quick: "简答版" };
