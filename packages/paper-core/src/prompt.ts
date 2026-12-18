/**
 * Minimal AI prompt template builder (M1 external-AI loop: generate prompt -> copy -> paste back).
 * Outputs format directly compatible with backend/text_parser.py.
 */

import { getSectionTypeLabel, getSubjectLabel } from "./constants.ts";
import type { AiPromptOptions } from "./types.ts";

export function buildAiQuestionPrompt(options: AiPromptOptions): string {
  const subject = getSubjectLabel(options.subjectId);
  const grade = (options.grade || "").trim();
  const topic = (options.topic || "").trim() || "阶段综合练习";
  const secType = options.sectionType || "choice";
  const secLabel = getSectionTypeLabel(secType).replace(/\s*\([^)]+\)\s*$/, "");
  const count = Math.max(1, Math.min(30, options.questionCount ?? 5));
  const difficulty = options.difficulty ?? "中等";
  const extra = (options.extraRequirements || "").trim();

  const headerDesc = [grade, subject, `主题「${topic}」`, `难度：${difficulty}`]
    .filter(Boolean)
    .join("，");

  const lines: string[] = [
    `请帮我原创 ${count} 道${secLabel}（${headerDesc}），严格按以下纯文本格式输出，不要加多余开场白或 Markdown 代码块，方便我直接粘贴进 TutorOS Paper 排版：`,
    "",
    `标题：${grade ? `${grade}${subject}` : subject}${topic}练习卷`,
    `大题：${secLabel} | ${secType} | ${secType === "choice" ? 3 : 5}`,
    "说明：请认真审题并按要求作答。",
    "",
    "1. （题干内容，行内数学公式用 $...$，独立公式用 $$...$$）",
  ];

  if (secType === "choice" || secType === "reading" || secType === "cloze") {
    lines.push("A. 选项A", "B. 选项B", "C. 选项C", "D. 选项D");
  }

  lines.push(
    "答案：（准确标准答案）",
    "解析：（简明解题思路）",
    "",
    `要求：共输出 ${count} 题，编号从 1. 到 ${count}. 连续递增；每题必须包含「答案：」和「解析：」。`
  );

  if (extra) {
    lines.push(`补充要求：${extra}`);
  }

  return lines.join("\n");
}
