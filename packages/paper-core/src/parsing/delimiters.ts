import { RUBRIC_LEADING_PREFIX_RE } from "./grammar.ts";

export function stripRubricPrefix(text: string): string {
  return String(text || "").trim().replace(RUBRIC_LEADING_PREFIX_RE, "").trim();
}
export function splitOutsideMath(text: string, separators: string, keepEmpty = false): string[] {
  const parts: string[] = [];
  let delimiter = "", start = 0;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === "\\" && i + 1 < text.length && ("$|" + separators).includes(text[i + 1])) {
      i++;
    } else if (ch === "$") {
      const token = delimiter !== "$" && text[i + 1] === "$" ? "$$" : "$";
      if (!delimiter) delimiter = token;
      else if (delimiter === token) delimiter = "";
      i += token.length - 1;
    } else if (!delimiter && separators.includes(ch)) {
      parts.push(text.slice(start, i).trim());
      start = i + 1;
    }
  }
  parts.push(text.slice(start).trim());
  return keepEmpty ? parts : parts.filter(Boolean);
}

export function splitAnswers(rawVal: string): string[] {
  return splitOutsideMath(rawVal, "|").map(part => part.replace(/\\\|/g, "|"));
}
