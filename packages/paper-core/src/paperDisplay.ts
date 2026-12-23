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
  const patterns = [
    /(?:限时|时长|用时|时间|建议时间|建议用时|作答时间)\s*[:：]?\s*(\d{1,3})\s*(?:分钟|min(?:utes?)?)/gi,
    /(\d{1,3})\s*分钟/g,
  ];
  for (const pat of patterns) {
    const matches = [...src.matchAll(pat)].map((m) => Number(m[1])).filter((n) => Number.isInteger(n) && n >= 1 && n <= 600);
    const unique = new Set(matches);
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
