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
  { value: "true_false", label: "判断题 (true_false)" },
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

export function gradeFromTitle(title: string) {
  return title.match(/[一二三四五六七八九1-9]年级|[高初][一二三]/)?.[0];
}

const EXTRA_SUBJECT_LABELS: Record<string, string> = {
  history: "历史",
  geography: "地理",
  biology: "生物",
  politics: "道德与法治",
  morality: "道德与法治",
  science: "科学",
  social: "社会",
  it: "信息技术",
};

export function getSubjectLabel(subjectId: string): string {
  const found = SUBJECT_OPTIONS.find((s) => s.value === subjectId);
  if (found) return found.label;
  return EXTRA_SUBJECT_LABELS[subjectId] || subjectId;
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

const TF_PAIRS: ReadonlySet<string>[] = [
  new Set(["正确", "错误"]),
  new Set(["对", "错"]),
  new Set(["true", "false"]),
  new Set(["t", "f"]),
  new Set(["√", "×"]),
  new Set(["✓", "✗"]),
  new Set(["是", "否"]),
];

const TRAILING_EMPTY_PAREN_RE = /[\s\u3000]*[（(][\s\u3000]*[）)][\s\u3000]*$/;

function normTfToken(text: string): string {
  return String(text || "")
    .replace(/[\s.。!！、，,；;()（）]+/g, "")
    .toLowerCase();
}

export function isBinaryTfOptions(
  options: Array<{ text: string } | string> | undefined
): boolean {
  if (!Array.isArray(options) || options.length !== 2) return false;
  const pair = new Set(
    options.map((o) => normTfToken(typeof o === "string" ? o : o.text))
  );
  if (pair.size !== 2) return false;
  return TF_PAIRS.some((allowed) => {
    for (const v of pair) {
      if (!allowed.has(v)) return false;
    }
    return true;
  });
}

export function mapTfAnswerFromOptions(
  answer: string,
  options: Array<{ text: string } | string> | undefined
): string {
  const ans = String(answer || "").trim();
  const upper = ans.toUpperCase();
  if ((upper === "A" || upper === "B") && options && isBinaryTfOptions(options)) {
    const opt = options[upper === "A" ? 0 : 1];
    const text = typeof opt === "string" ? opt : opt.text;
    return String(text || "").trim() || ans;
  }
  return ans;
}

export function normalizeTrueFalseStem(stem: string): string {
  const text = String(stem || "").trimEnd();
  if (!text) return "（\u3000\u3000）";
  const cleaned = text.replace(TRAILING_EMPTY_PAREN_RE, "").trimEnd();
  return `${cleaned}（\u3000\u3000）`;
}

export function isTrueFalseQuestion(
  q: { qtype?: string; options?: Array<{ text: string } | string> },
  sectionType = ""
): boolean {
  return (
    sectionType === "true_false" ||
    q.qtype === "true_false" ||
    isBinaryTfOptions(q.options)
  );
}

const INLINE_BLANK_ONLY_STEM_RE =
  /^(?:[（(\[]\s*\d+\s*[)）\]]\s*(?:_{2,}|＿{2,})?|第?\s*\d+\s*(?:空|题)?\s*[.．、]?|_{2,}\s*\d*\s*_{0,}|＿{2,}\s*\d*\s*＿{0,}|\[\[\s*\d+\s*\]\])$/;

const PASSAGE_INLINE_BLANK_TOKEN_RE =
  /(?:[（(]\s*\d+\s*[)）]\s*(?:_{2,}|＿{2,})|(?:_{2,}|＿{2,})\s*\d+\s*(?:_{2,}|＿{2,})|\[\[\s*\d+\s*\]\])/;

export function passageHasInlineBlanks(passage?: string): boolean {
  return Boolean(passage && PASSAGE_INLINE_BLANK_TOKEN_RE.test(passage));
}

export function isPassageInlineBlankOnly(q: {
  stem?: string;
  options?: unknown[];
  subparts?: unknown[];
  media?: unknown[];
}, passage = ""): boolean {
  const stem = (q.stem || "").trim();
  if (
    (q.options && q.options.length > 0) ||
    (q.subparts && q.subparts.length > 0) ||
    (q.media && q.media.length > 0)
  ) {
    return false;
  }
  const clue = /^[（(](\d+)[)）]\s*[_＿]{2,}\s*[（(]([^()（）]+)[)）]$/.exec(stem);
  if (clue) {
    return [...passage.matchAll(/[（(](\d+)[)）]\s*[_＿]{2,}\s*[（(]([^()（）]+)[)）]/g)]
      .some(m => m[1] === clue[1] && m[2].trim().replace(/[\s,，]+/g, " ") === clue[2].trim().replace(/[\s,，]+/g, " "));
  }
  return !stem || INLINE_BLANK_ONLY_STEM_RE.test(stem);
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
    id: "timeline", label: "时间轴", spec: JSON.stringify({kind:"timeline",events:[{year:1911,label:"辛亥革命"},{year:1919,label:"五四运动"}]},null,2),
  },
  ...([
    ["function","函数",{expression:"2*x-1",x_range:[-3,4],y_range:[-4,5]}],
    ["conic","椭圆",{a:5,b:3,show_foci:false}],
    ["solid_geometry","立体几何",{shape:"cube",side:4}],
    ["quadrilateral","四边形",{points:[[0,0],[6,0],[5,3],[1,3]],labels:["A","B","C","D"]}],
    ["circle","圆",{center:[0,0],radius:3}],
    ["bar","柱状图",{labels:["甲","乙","丙"],values:[6,10,8]}],
    ["line","折线图",{labels:["1月","2月","3月"],values:[6,10,8]}],
    ["pie","扇形图",{labels:["甲","乙","丙"],values:[30,50,20]}],
  ] as const).map(([id,label,options])=>({id,label,spec:JSON.stringify({kind:id,...options},null,2)})),
  {id:"meter",label:"仪表读数",spec:JSON.stringify({kind:"meter",min:0,max:4,value:2.6,unit:"A"},null,2)},
  {id:"circuit",label:"串联电路",spec:JSON.stringify({kind:"circuit",closed:false},null,2)},
  {id:"ticket",label:"英文票据",spec:JSON.stringify({kind:"ticket",event:"SCIENCE FAIR",date:"May 12",time:"10:00 AM",seat:"B12",price:"$8"},null,2)},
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
          { label: "N", angle: 120, length: 156 },
        ],
      },
      null,
      2
    ),
  },
];
