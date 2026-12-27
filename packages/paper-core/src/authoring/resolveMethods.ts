import { taskIntent } from "./taskIntent.ts";
import { resolveEducationStage } from "./data/scopes/stages.ts";
import { CHINESE_METHOD_CARDS } from "./data/methods/chinese.ts";
import { ENGLISH_METHOD_CARDS } from "./data/methods/english/index.ts";
import { GENERAL_METHOD_CARDS } from "./data/methods/general.ts";
import { MATH_METHOD_CARDS } from "./data/methods/math.ts";
import { SCIENCE_METHOD_CARDS } from "./data/methods/science.ts";
import { SOCIAL_METHOD_CARDS } from "./data/methods/social.ts";
import { normalizeAuthoringSubject } from "./resolveBlueprint.ts";
import type { MethodCard, PaperSpec, TeachingGoal } from "./types.ts";

export const ALL_METHOD_CARDS: MethodCard[] = [
  ...GENERAL_METHOD_CARDS,
  ...ENGLISH_METHOD_CARDS,
  ...MATH_METHOD_CARDS,
  ...SCIENCE_METHOD_CARDS,
  ...CHINESE_METHOD_CARDS,
  ...SOCIAL_METHOD_CARDS,
];

export function inferTeachingGoal(spec: PaperSpec): TeachingGoal {
  const mode = (spec.mode || "").trim();
  const req = (spec.requirement || "").trim();
  if (mode === "错题变式" || /变式/.test(req)) return "error_adaptation";
  if (mode === "基础补弱") return "foundation_remediation";
  if (mode === "考前复习") return "pre_exam_review";
  if (mode === "随堂小测") return "quick_quiz";
  if (mode === "专项训练" || /辨析|专项|区分/.test(req)) return "knowledge_discrimination";
  return "comprehensive_exam";
}

function inferRequestedSectionTypes(spec: PaperSpec): Set<string> {
  const types = new Set<string>();
  for (const sec of spec.sections) {
    if (sec.type === "fill" && spec.subject === "english") {
      if (/拼写|首字母|单词填空/.test(sec.title ?? "")) types.add("fill");
      else if (/语法填空/.test(sec.title ?? "")) types.add("grammar");
    } else types.add(sec.type);
  }
  if ((!spec.fullSectionCount && /实验|材料题|材料分析|探究/.test(spec.requirement)) ||
      spec.sections.some(s => /实验|材料|探究/.test(s.title ?? "") || ["experiment", "material"].includes(s.type))) {
    types.add("evidence");
  }
  if (spec.sections.length > 0) return types;

  // When spec has no locked sections (free-form request), load only section types
  // explicitly mentioned in teacher requirement to prevent irrelevant rule bloat.
  const req = (spec.requirement || "").replace(/(?:不要|不用|去掉|不含|取消)\s*(?:任务型阅读|作文|写作|书面表达|完形填空|完形|单词拼写|语法填空|选词填空|阅读理解)/g, "");
  if (/阅读/.test(req.replace(/任务型阅读/g, ""))) types.add("reading");
  if (/任务型阅读/.test(req)) types.add("task_reading");
  if (/完形/.test(req)) types.add("cloze");
  if (/选词填空/.test(req)) types.add("word_bank");
  if (/单词拼写|首字母填空/.test(req)) types.add("fill");
  if (/语法填空|语填|所给词.{0,8}形式|括号.{0,8}填空/.test(req)) types.add("grammar");
  if (/作文|写作|书面表达/.test(req)) types.add("writing");
  return types;
}

/**
 * Assemble only the method cards applicable to the current PaperSpec's subject,
 * active section types, and teaching goal. Zero cross-subject leakage.
 */
export function resolveMethods(spec: PaperSpec): MethodCard[] {
  const goal = inferTeachingGoal(spec);
  const activeTypes = inferRequestedSectionTypes(spec);
  const subject = normalizeAuthoringSubject(spec.subject);
  const req = spec.requirement || "";

  const matched = ALL_METHOD_CARDS.filter((card) => {
    const subjectOk = card.subject === "general" || card.subject === subject ||
      (card.subject === "science" && ["physics", "chemistry", "biology"].includes(subject)) ||
      (card.subject === "social" && ["history", "geography", "politics", "morality"].includes(subject));
    if (!subjectOk) return false;
    const typeOk = card.sectionType === "*" || activeTypes.has(card.sectionType);
    if (!typeOk) return false;
    if (card.skipWhenRequirementMatches && card.skipWhenRequirementMatches.test(req)) {
      return false;
    }
    return card.goals.includes(goal) || card.sectionType !== "*";
  });

  // Never mutate registry entries. Constraints are scoped to this call, including retries.
  const stage = resolveEducationStage(spec.grade, req);
  const {drillOnly, quantityOnly} = taskIntent(spec);
  return matched.sort((a, b) => a.priority - b.priority).map(card => {
    const instructions = [...(card.instructions ?? [])];
    const hardRules = [...(card.hardRules ?? [])];
    if (card.id === "english.reading.comprehension" && stage === "junior" &&
        !/(?:\d+|[一二三四五六七八九十百]+)\s*(?:个?单词|词|words?)/i.test(req)) {
      if (/七|初一|7/.test(spec.grade || "")) instructions.push("一般短文每篇约 160–220 词，票据等短文本按信息量调整。");
      else if (/八|九|初[二三]|[89]/.test(spec.grade || "")) instructions.push("一般短文每篇约 220–320 词，短应用文按需调整。");
    }
    if (card.id === "math.core.v1" && (drillOnly || quantityOnly)) {
      return {...card,
        hardRules: ["逐题独立计算并反验，核对运算范围、单位和结果。"],
        instructions: [quantityOnly ? "让学生从图中读取必要条件，核对图、算式与问题的对应关系。" :
          "每道算式独立成题，保留教师指定的运算方法，解析说明关键一步。"]};
    }
    if (card.id === "science.core.v1") {
      if (subject === "physics" || subject === "science") hardRules.push("涉及重力数值计算时说明 g 取值，受力方向有依据。未交代纸板 F 或法线 ON 等图中标识时不得直接设问。");
      if (subject === "chemistry" || subject === "science") hardRules.push("化学方程式配平并核对反应条件，按需标注气体或沉淀。");
      if (subject === "biology") instructions.push("区分观察事实与机制推断，明确样本与比较条件。");
    }
    return {...card, instructions, hardRules};
  });
}
