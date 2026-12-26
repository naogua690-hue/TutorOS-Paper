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
    types.add(sec.type);
  }
  if (/实验|材料题|材料分析|探究/.test(spec.requirement) ||
      spec.sections.some(s => /实验|材料|探究/.test(s.title ?? "") || ["experiment", "material"].includes(s.type))) {
    types.add("evidence");
  }
  if (spec.sections.length > 0) return types;

  // When spec has no locked sections (free-form request), load only section types
  // explicitly mentioned in teacher requirement to prevent irrelevant rule bloat.
  const req = (spec.requirement || "").replace(/(?:不要|不用|去掉|不含|取消)\s*(?:作文|写作|书面表达|完形填空|完形|单词拼写|语法填空|选词填空|阅读理解)/g, "");
  if (/阅读理解|阅读/.test(req)) types.add("reading");
  if (/任务型阅读/.test(req)) types.add("task_reading");
  if (/完形/.test(req)) types.add("cloze");
  if (/选词填空/.test(req)) types.add("word_bank");
  if (/单词拼写|词汇运用/.test(req)) types.add("fill");
  if (/语法填空|语填/.test(req)) types.add("grammar");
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
    const subjectOk = card.subject === "general" || card.subject === subject;
    if (!subjectOk) return false;
    const typeOk = card.sectionType === "*" || activeTypes.has(card.sectionType);
    if (!typeOk) return false;
    if (card.skipWhenRequirementMatches && card.skipWhenRequirementMatches.test(req)) {
      return false;
    }
    return card.goals.includes(goal) || card.sectionType !== "*";
  });

  return matched.sort((a, b) => a.priority - b.priority);
}
