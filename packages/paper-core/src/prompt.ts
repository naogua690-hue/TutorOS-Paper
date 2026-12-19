/**
 * AI Prompt Builder v2 (M1 external-AI loop: generate prompt -> copy -> paste back).
 * Supports 3 teacher modes (single / blueprint / adapt), section-specific Paste Protocol v1
 * examples (passage/word_bank/cloze/subparts), and subject-aware quality guardrails.
 * Strictly platform-agnostic: zero DOM, zero Node dependencies.
 */

import { getSectionTypeLabel, getSubjectLabel } from "./constants.ts";
import type { AiPromptOptions, AiPromptSectionSpec } from "./types.ts";

export interface AiBlueprintPreset {
  id: string;
  label: string;
  subjectIds: string[];
  sections: AiPromptSectionSpec[];
}

export const AI_BLUEPRINT_PRESETS: AiBlueprintPreset[] = [
  {
    id: "math_quiz",
    label: "随堂小测（4选+2填+2解）",
    subjectIds: ["math", "physics", "chemistry", "zj_science", "general"],
    sections: [
      { sectionType: "choice", count: 4, scoreEach: 4 },
      { sectionType: "fill", count: 2, scoreEach: 4 },
      { sectionType: "solution", count: 2, scoreEach: 10 },
    ],
  },
  {
    id: "english_reading_pack",
    label: "英语读写练（阅读4+语填5+写作1）",
    subjectIds: ["english"],
    sections: [
      { sectionType: "reading", count: 4, scoreEach: 2 },
      { sectionType: "grammar", count: 5, scoreEach: 1.5 },
      { sectionType: "writing", count: 1, scoreEach: 15 },
    ],
  },
  {
    id: "humanities_quiz",
    label: "文科综合（4选+2简答）",
    subjectIds: ["chinese", "zj_social"],
    sections: [
      { sectionType: "choice", count: 4, scoreEach: 3 },
      { sectionType: "short_answer", count: 2, scoreEach: 8 },
    ],
  },
];

function cleanSectionLabel(sectionType: string, customTitle?: string): string {
  if (customTitle && customTitle.trim()) return customTitle.trim();
  return getSectionTypeLabel(sectionType).replace(/\s*\([^)]+\)\s*$/, "");
}

function defaultScoreForType(sectionType: string): number {
  switch (sectionType) {
    case "choice":
      return 3;
    case "reading":
      return 2;
    case "cloze":
    case "grammar":
    case "word_bank":
      return 1.5;
    case "writing":
      return 15;
    case "solution":
    case "calculation":
      return 8;
    default:
      return 4;
  }
}

export function getSubjectQualityRules(subjectId: string): string[] {
  if (["math", "physics", "chemistry", "zj_science"].includes(subjectId)) {
    return [
      "公式规范：行内公式用 $...$，独立公式用 $$...$$，不要使用 Unicode 乱码或未闭合花括号。",
      "命题质量：已知条件充分且无歧义，计算结果尽量简洁（整数、最简分数或最简根式）；选择题 4 个选项结构相近、唯一正确，干扰项来自典型易错点。",
    ];
  }
  if (subjectId === "english") {
    return [
      "语篇质量：英语表达自然地道，难度贴合目标年级课标；阅读理解短文约 180–260 词，题干覆盖细节、推理与主旨，避免原句照抄送分。",
      "选项与空号：选择题 A–D 词性与长度尽量均衡且唯一正确；完形/语填/选词填空的文章空号必须与下方题号严格一一对应。",
    ];
  }
  if (["chinese", "zj_social"].includes(subjectId)) {
    return [
      "材料与设问：材料准确客观，设问体现层次（概括→分析→探究）；主观题参考答案分点表述并注明得分要点。",
    ];
  }
  return [
    "命题质量：题干表述清晰无歧义，选择题唯一正确，主观题参考答案分点清晰。",
  ];
}

function buildSectionExample(spec: AiPromptSectionSpec, startNo: number): string[] {
  const secType = spec.sectionType || "choice";
  const label = cleanSectionLabel(secType, spec.title);
  const score = spec.scoreEach ?? defaultScoreForType(secType);
  const n1 = startNo;
  const n2 = startNo + 1;
  const lines: string[] = [
    `大题：${label} | ${secType} | ${score}`,
  ];

  if (secType === "reading") {
    lines.push(
      "说明：阅读下面短文，从每题所给的 A、B、C、D 四个选项中选出最佳选项。",
      "材料：",
      "（此处放完整阅读短文，可分自然段）",
      "材料结束",
      `${n1}. （阅读题干）`,
      "A. 选项A",
      "B. 选项B",
      "C. 选项C",
      "D. 选项D",
      "答案：B",
      "解析：（定位原文依据并简述排除项）",
      "组结束"
    );
  } else if (secType === "cloze") {
    lines.push(
      "说明：阅读下面短文，掌握其大意，然后从各题所给的四个选项中选出最佳选项。",
      "材料：",
      `（短文正文，空位用 ___${n1}___ 、 ___${n2}___ 标出）`,
      "材料结束",
      `${n1}. （可选空位说明，可留空）`,
      "A. word1",
      "B. word2",
      "C. word3",
      "D. word4",
      "答案：A",
      "解析：（语境与词义辨析）",
      "组结束"
    );
  } else if (secType === "word_bank" || secType === "grammar") {
    lines.push(
      secType === "word_bank"
        ? "说明：阅读短文，从方框中选择恰当的词并用其正确形式填空。"
        : "说明：阅读短文，在空白处填入一个适当的词，或填入括号中所给单词的正确形式。",
      "材料：",
      ...(secType === "word_bank" ? ["备选词：word1　word2　word3（比空数多 1 个干扰词）"] : []),
      `（短文正文，空位用 (${n1})____ 、 (${n2})____ 标出）`,
      "材料结束",
      `${n1}. 第 (${n1}) 空应填入：`,
      "答案：（正确词形）",
      "解析：（语法与搭配依据）",
      "组结束"
    );
  } else if (secType === "task_reading") {
    lines.push(
      "说明：阅读下面材料，按要求完成下列各题。",
      "材料：",
      "（完整材料文本）",
      "材料结束",
      `${n1}. （信息提取或任务问句）`,
      "答案：（标准答案）",
      "解析：（原文定位与作答要点）",
      "组结束"
    );
  } else if (secType === "solution" || secType === "calculation") {
    lines.push(
      "说明：请写出必要的演算过程或推理步骤。",
      `${n1}. （主题干，若含多小问，后续每行前面加两个空格缩进）`,
      "  (1) 第一小问内容；",
      "  (2) 第二小问内容。",
      "答案：(1) 第一小问答案；(2) 第二小问答案",
      "解析：(1) 关键步骤；",
      "  (2) 关键步骤与最终结论。"
    );
  } else if (secType === "writing") {
    lines.push(
      "说明：根据所给提示完成书面表达，注意字数与卷面结构。",
      `${n1}. （完整写作情境、要点提示与字数要求）`,
      "答案：（一篇完整高分范文）",
      "解析：（审题要点与评分细则：内容分 / 语言分 / 结构分）"
    );
  } else if (secType === "fill") {
    lines.push(
      "说明：请将最简结果填在横线上。",
      `${n1}. （填空题干，空格用 ______ 表示）`,
      "答案：（单空直接写答案；若同题多空用 | 分隔，如 3 | -2）",
      "解析：（简明推导过程）"
    );
  } else if (secType === "choice") {
    lines.push(
      "说明：请选出最符合题意的一项。",
      `${n1}. （题干内容）`,
      "A. 选项A",
      "B. 选项B",
      "C. 选项C",
      "D. 选项D",
      "答案：A",
      "解析：（简明解题思路与错项分析）"
    );
  } else {
    lines.push(
      "说明：请认真审题并按要求作答。",
      `${n1}. （题干内容）`,
      "答案：（准确标准答案）",
      "解析：（简明解题思路）"
    );
  }

  return lines;
}

export function buildAiQuestionPrompt(options: AiPromptOptions): string {
  const mode = options.mode ?? "single";
  const subject = getSubjectLabel(options.subjectId);
  const grade = (options.grade || "").trim();
  const topic = (options.topic || "").trim() || "阶段综合练习";
  const difficulty = options.difficulty ?? "中等";
  const extra = (options.extraRequirements || "").trim();
  const refMaterial = (options.referenceMaterial || "").trim();

  const specs: AiPromptSectionSpec[] =
    mode === "blueprint" && options.sections && options.sections.length > 0
      ? options.sections.map((s) => ({
          ...s,
          count: Math.max(1, Math.min(30, s.count)),
        }))
      : [
          {
            sectionType: options.sectionType || "choice",
            count: Math.max(1, Math.min(30, options.questionCount ?? 5)),
          },
        ];

  const totalCount = specs.reduce((acc, s) => acc + s.count, 0);
  const headerDesc = [grade, subject, `主题「${topic}」`, `难度：${difficulty}`]
    .filter(Boolean)
    .join("，");

  const lines: string[] = [];

  if (mode === "adapt") {
    const first = specs[0];
    const secLabel = cleanSectionLabel(first.sectionType, first.title);
    lines.push(
      `请基于我提供的参考原题/材料，帮我原创改编 ${first.count} 道同考点、同难度的${secLabel}（${headerDesc}）。`,
      "改编要求：保留核心考点与能力层次，但必须更换情境、数据或文本表述，严禁照抄原题数值或原句。"
    );
  } else if (mode === "blueprint") {
    const planText = specs
      .map((s) => `${cleanSectionLabel(s.sectionType, s.title)} ${s.count} 题`)
      .join(" + ");
    lines.push(
      `请帮我原创一套完整练习卷（${headerDesc}），包含：${planText}（共 ${totalCount} 题）。`
    );
  } else {
    const first = specs[0];
    const secLabel = cleanSectionLabel(first.sectionType, first.title);
    lines.push(
      `请帮我原创 ${first.count} 道${secLabel}（${headerDesc}）。`
    );
  }

  lines.push(
    "严格按以下纯文本协议输出，不要输出开场白、结束语或 Markdown 代码块（不要写 ```），方便我直接粘贴进 TutorOS Paper 自动识别排版：",
    "",
    `标题：${grade ? `${grade}${subject}` : subject}${topic}练习卷`
  );

  let cursor = 1;
  for (const spec of specs) {
    lines.push("", ...buildSectionExample(spec, cursor));
    cursor += spec.count;
  }

  lines.push(
    "",
    "【硬性格式与质量要求】",
    `1. 题号连续：全卷共输出 ${totalCount} 题，题号从 1. 到 ${totalCount}. 连续递增，严禁跳号或重启编号。`,
    "2. 完整字段：每题必须包含「答案：」和「解析：」；如题干或解析需换行，续行开头必须加两个半角空格。",
    "3. 大题标题：不要在「大题：」后自己加“一、/二、”，系统导出时会自动编号。"
  );

  const subjectRules = getSubjectQualityRules(options.subjectId);
  subjectRules.forEach((rule, idx) => {
    lines.push(`${idx + 4}. ${rule}`);
  });

  if (extra) {
    lines.push(`${subjectRules.length + 4}. 教师补充要求：${extra}`);
  }

  if (mode === "adapt" && refMaterial) {
    lines.push("", "【参考原题 / 素材】", refMaterial);
  }

  return lines.join("\n");
}
