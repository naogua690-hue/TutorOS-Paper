/**
 * Shared domain constants & title helpers for TutorOS Paper.
 * Zero DOM / Node dependencies.
 */

export interface SelectOption {
  value: string;
  label: string;
}

export const SUBJECT_OPTIONS: SelectOption[] = [
  { value: "math", label: "数学" },
  { value: "english", label: "英语" },
  { value: "chinese", label: "语文" },
  { value: "zj_science", label: "科学" },
  { value: "physics", label: "物理" },
  { value: "chemistry", label: "化学" },
  { value: "zj_social", label: "社会 / 文综" },
  { value: "general", label: "通用" },
];

export const SECTION_TYPE_OPTIONS: SelectOption[] = [
  { value: "choice", label: "选择题 (choice)" },
  { value: "fill", label: "填空题 (fill)" },
  { value: "calculation", label: "计算题 (calculation)" },
  { value: "solution", label: "解答题 (solution)" },
  { value: "short_answer", label: "简答题 (short_answer)" },
  { value: "reading", label: "阅读理解 (reading)" },
  { value: "cloze", label: "完形填空 (cloze)" },
  { value: "grammar", label: "语法填空 (grammar)" },
  { value: "word_bank", label: "选词填空 (word_bank)" },
  { value: "task_reading", label: "任务型阅读 (task_reading)" },
  { value: "translation", label: "翻译 (translation)" },
  { value: "writing", label: "写作 / 作文 (writing)" },
  { value: "general", label: "通用 (general)" },
];

export const CN_SECTION_NUMERALS = [
  "一",
  "二",
  "三",
  "四",
  "五",
  "六",
  "七",
  "八",
  "九",
  "十",
] as const;

const LEADING_CN_NUMERAL_RE = /^[一二三四五六七八九十百]+[、.．]\s*/;

export function getSubjectLabel(subjectId: string): string {
  const found = SUBJECT_OPTIONS.find((s) => s.value === subjectId);
  return found ? found.label : subjectId;
}

export function getSectionTypeLabel(sectionType: string): string {
  const found = SECTION_TYPE_OPTIONS.find((s) => s.value === sectionType);
  return found ? found.label : sectionType;
}

export function getChineseSectionNumeral(indexZeroBased: number): string {
  if (indexZeroBased >= 0 && indexZeroBased < CN_SECTION_NUMERALS.length) {
    return CN_SECTION_NUMERALS[indexZeroBased];
  }
  return String(indexZeroBased + 1);
}

export function stripLeadingSectionNumeral(title: string): string {
  const trimmed = (title || "").trim();
  const stripped = trimmed.replace(LEADING_CN_NUMERAL_RE, "").trim();
  return stripped || trimmed;
}

export function formatSectionHeading(indexZeroBased: number, title: string): string {
  const numeral = getChineseSectionNumeral(indexZeroBased);
  const clean = stripLeadingSectionNumeral(title) || `大题 ${indexZeroBased + 1}`;
  return `${numeral}、${clean}`;
}

export interface DiagramPreset {
  id: string;
  label: string;
  spec: string;
}

export const DIAGRAM_PRESETS: DiagramPreset[] = [
  {
    id: "number_line",
    label: "数轴区间",
    spec: JSON.stringify(
      {
        kind: "number_line",
        range: [-5, 5],
        interval: [-1, 3, true, false],
      },
      null,
      2
    ),
  },
  {
    id: "triangle",
    label: "直角三角形",
    spec: JSON.stringify(
      {
        kind: "triangle",
        points: [
          [0, 3],
          [0, 0],
          [4, 0],
        ],
        labels: ["A", "B", "C"],
        right_angles: ["ABC"],
      },
      null,
      2
    ),
  },
  {
    id: "force_diagram",
    label: "斜面受力",
    spec: JSON.stringify(
      {
        kind: "force_diagram",
        scene: "incline",
        angle: 30,
        title: "斜面木块受力示意图",
        forces: [
          { label: "G", angle: -90, length: 180 },
          { label: "N", angle: 60, length: 156 },
          { label: "f", angle: 150, length: 90 },
        ],
      },
      null,
      2
    ),
  },
];
