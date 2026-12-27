import { resolveEducationStage } from "./data/scopes/stages.ts";
import { GENERAL_BLUEPRINTS } from "./data/blueprints/general/index.ts";
import { ZHEJIANG_CHINESE_BLUEPRINTS } from "./data/blueprints/zhejiang/chinese.ts";
import { ZHEJIANG_ENGLISH_BLUEPRINTS } from "./data/blueprints/zhejiang/english.ts";
import { ZHEJIANG_MATH_BLUEPRINTS } from "./data/blueprints/zhejiang/math.ts";
import { ZHEJIANG_SCIENCE_BLUEPRINTS } from "./data/blueprints/zhejiang/science.ts";
import { ZHEJIANG_SOCIAL_BLUEPRINTS } from "./data/blueprints/zhejiang/social.ts";
import type {
  AuthoringInput,
  PaperSpecBlueprintRef,
  PaperSpecSection,
  RegionSpecV2,
} from "./types.ts";

export const BUILTIN_BLUEPRINTS: RegionSpecV2[] = [
  ...ZHEJIANG_ENGLISH_BLUEPRINTS,
  ...ZHEJIANG_MATH_BLUEPRINTS,
  ...ZHEJIANG_SCIENCE_BLUEPRINTS,
  ...ZHEJIANG_CHINESE_BLUEPRINTS,
  ...ZHEJIANG_SOCIAL_BLUEPRINTS,
  ...GENERAL_BLUEPRINTS,
];

export interface ResolvedBlueprint {
  sections: PaperSpecSection[];
  blueprintSource?: PaperSpecBlueprintRef;
  unresolvedNotes: string[];
}

function norm(v?: string): string {
  return String(v || "").trim().toLowerCase();
}

function cloneSectionsFromBlueprint(bp: RegionSpecV2): PaperSpecSection[] {
  return bp.sections.map((sec) => ({
    id: sec.id,
    type: sec.type,
    title: sec.title,
    ...(sec.requirements?.length ? { requirements: [...sec.requirements] } : {}),
    groups: sec.groups.map((g) => ({
      id: g.id,
      ...(g.label ? { label: g.label } : {}),
      count: g.count,
      ...(g.itemPoints ? { itemPoints: [...g.itemPoints] } : { points: g.points }),
      ...(g.hasPassage ? { hasPassage: true } : {}),
      ...(g.wordBankSize ? { wordBankSize: g.wordBankSize } : {}),
      ...(g.requirements?.length ? { requirements: [...g.requirements] } : {}),
    })),
  }));
}

function wantsZhongkaoStructure(input: AuthoringInput): boolean {
  const combined = `${input.examType || ""} ${input.mode || ""} ${input.requirement || ""}`;
  return /中考|会考|学考|升学模拟/.test(combined);
}

function wantsFullExamStructure(input: AuthoringInput): boolean {
  const combined = `${input.examType || ""} ${input.mode || ""} ${input.requirement || ""}`;
  return /综合试卷|模拟卷|期末|期中|全卷|套卷|中考/.test(combined);
}

const ZHEJIANG_CITY_RE = /(温州|宁波|杭州|金华|舟山|台州|嘉兴|湖州|丽水|衢州|绍兴)市?/;
const EXPLICIT_PROVINCE_RE = /(浙江|北京|天津|上海|重庆|江苏|广东|山东|河南|河北|湖南|湖北|四川|安徽|福建|江西|陕西|山西|辽宁|吉林|黑龙江|云南|贵州|广西|海南|甘肃|青海|宁夏|新疆|西藏|内蒙古)(?:省|市|壮族自治区|回族自治区|维吾尔自治区|自治区)?/;

/**
 * High-confidence region extraction from free-text requirement when input.region is empty.
 * Never guesses when no explicit province/city name is present.
 */
export function inferRegionFromRequirement(requirement?: string): string {
  const req = String(requirement || "").trim();
  if (!req) return "";
  const zjCity = ZHEJIANG_CITY_RE.exec(req);
  if (zjCity) return zjCity[1];
  const province = EXPLICIT_PROVINCE_RE.exec(req);
  if (province) return province[1];
  return "";
}

function regionMatches(userRegion: string, bpRegion: string): boolean {
  const u = norm(userRegion);
  const b = norm(bpRegion);
  if (!u || !b) return false;
  if (b === "浙江" && /^(?:温州|宁波|杭州|金华|舟山|台州|嘉兴|湖州|丽水|衢州|绍兴)市?$/.test(u)) return true;
  return u === b || u.includes(b) || (u.length >= 2 && b.includes(u));
}

/**
 * High-confidence, non-brittle local adjustment from teacher free text:
 * - Explicit exclusions ("不要作文", "作文先不要", "去掉完形")
 * - Targeted reading passage note ("阅读理解D篇是科技类文章")
 * Anything complex or ambiguous is preserved in requirement text and flagged in unresolvedNotes.
 */
function applyHighConfidenceAdjustments(
  sections: PaperSpecSection[],
  requirement: string,
): { sections: PaperSpecSection[]; unresolvedNotes: string[] } {
  const req = (requirement || "").trim();
  if (!req || !sections.length) {
    return { sections, unresolvedNotes: [] };
  }

  let next = sections.map((s) => ({
    ...s,
    groups: s.groups.map((g) => ({
      ...g,
      ...(g.requirements ? { requirements: [...g.requirements] } : {}),
    })),
  }));
  const unresolvedNotes: string[] = [];

  // 1. Explicit exclusions (high confidence only)
  const exclusionRules: Array<{ re: RegExp; types: string[] }> = [
    { re: /(?:不要|不用|先不要|去掉|不含|取消)\s*(?:书面表达|作文|写作)|(?:书面表达|作文|写作)\s*(?:先不要|不要|不用|省略)/, types: ["writing"] },
    { re: /(?:不要|不用|先不要|去掉|不含|取消)\s*完形(?:填空)?|完形(?:填空)?\s*(?:先不要|不要|不用)/, types: ["cloze"] },
    { re: /(?:不要|不用|先不要|去掉|不含|取消)\s*任务型阅读|任务型阅读\s*(?:先不要|不要|不用)/, types: ["task_reading"] },
    { re: /(?:不要|不用|先不要|去掉|不含|取消)\s*语法填空|语法填空\s*(?:先不要|不要|不用)/, types: ["grammar"] },
    { re: /(?:不要|不用|先不要|去掉|不含|取消)\s*选词填空|选词填空\s*(?:先不要|不要|不用)/, types: ["word_bank"] },
  ];
  for (const [name, type] of Object.entries({选择:"choice", 填空:"fill", 解答:"solution", 阅读理解:"reading", 单词拼写:"fill"})) {
    exclusionRules.push({re: new RegExp('(?:不要|不用|去掉|不含|取消)\\s*'+name+'题?'), types:[type]});
  }
  for (const rule of exclusionRules) {
    if (rule.re.test(req)) {
      next = next.filter((sec) => !rule.types.includes(sec.type));
    }
  }

  // 2. Targeted reading passage requirement, e.g. "阅读理解D篇是科技类文章"
  const readingSlotRe = /阅读(?:理解)?\s*([A-Da-d])\s*篇\s*(?:是|为|用|采用|要求|改成|换成)?\s*([^，。；\s]{2,30})/g;
  for (const match of req.matchAll(readingSlotRe)) {
    const letter = match[1].toUpperCase();
    const note = match[2].trim();
    const readingSec = next.find((s) => s.type === "reading");
    if (readingSec) {
      const idx = letter.charCodeAt(0) - 65;
      const targetGroup =
        readingSec.groups.find((g) => g.label?.toUpperCase().startsWith(letter)) ||
        readingSec.groups[idx];
      if (targetGroup && note) {
        const list = targetGroup.requirements ?? [];
        if (!list.includes(note)) {
          targetGroup.requirements = [...list, note];
        }
      }
    }
  }

  // 3. Detect complex free-text structural overrides we deliberately do not guess with fragile regex
  const hasCustomCounts = /(?:\d+|[一二两三四五六七八九十]+)\s*(?:篇|道|题|空)/.test(req);
  if (hasCustomCounts) {
    unresolvedNotes.push("部分文字中的题量或细化要求未自动改写蓝图，已保留教师原话，可在蓝图确认条手动核对。");
  }

  return { sections: next, unresolvedNotes };
}

export function normalizeAuthoringSubject(subjectId?: string): string {
  const s = norm(subjectId);
  if (s === "zj_social") return "social";
  if (s === "zj_science") return "science";
  return s || "general";
}

export function resolveBlueprint(input: AuthoringInput): ResolvedBlueprint {
  // Precedence 1: Teacher explicitly locked sections in UI / API
  if (input.explicitSections && input.explicitSections.length > 0) {
    return {
      sections: input.explicitSections,
      blueprintSource: {
        id: "teacher_explicit",
        name: "教师已确认结构",
        status: "teacher_explicit",
      },
      unresolvedNotes: [],
    };
  }

  const allBlueprints: RegionSpecV2[] = [
    ...(input.customBlueprints ?? []),
    ...BUILTIN_BLUEPRINTS,
  ];

  // Precedence 2: Teacher explicitly picked a blueprint ID
  if (input.selectedBlueprintId) {
    const picked = allBlueprints.find((b) => b.id === input.selectedBlueprintId);
    if (picked) {
      const adjusted = applyHighConfidenceAdjustments(
        cloneSectionsFromBlueprint(picked),
        input.requirement,
      );
      return {
        sections: adjusted.sections,
        blueprintSource: {
          id: picked.id,
          name: picked.name,
          status: picked.sourceStatus,
          ...(picked.applicableYear ? { applicableYear: picked.applicableYear } : {}),
          ...(picked.templateNote ? { templateNote: picked.templateNote } : {}),
        },
        unresolvedNotes: adjusted.unresolvedNotes,
      };
    }
  }

  const stage = resolveEducationStage(input.grade, [input.requirement, input.examType].join(" "));
  const stageNames = { primary: "小学", junior: "初中", senior: "高中" };
  const matchesStage = (bp: RegionSpecV2) => stage != null &&
    (bp.stage === stage || bp.stage === stageNames[stage]);
  const subject = normalizeAuthoringSubject(input.subjectId);
  const region = (input.region || "").trim() || inferRegionFromRequirement(input.requirement);
  const zhongkaoRequested = wantsZhongkaoStructure(input);
  const fullExamRequested = wantsFullExamStructure(input);

  // Precedence 3: Teacher-saved custom blueprint matching (region, subject)
  if (region && input.customBlueprints?.length) {
    const customMatch = input.customBlueprints.find(
      (bp) => matchesStage(bp) && norm(bp.subjectId) === subject && regionMatches(region, bp.region),
    );
    if (customMatch) {
      const adjusted = applyHighConfidenceAdjustments(
        cloneSectionsFromBlueprint(customMatch),
        input.requirement,
      );
      return {
        sections: adjusted.sections,
        blueprintSource: {
          id: customMatch.id,
          name: customMatch.name,
          status: "custom",
          ...(customMatch.applicableYear ? { applicableYear: customMatch.applicableYear } : {}),
        },
        unresolvedNotes: adjusted.unresolvedNotes,
      };
    }
  }

  // Precedence 4: Verified regional blueprint matching (region, subject, examType)
  if (region && (zhongkaoRequested || fullExamRequested)) {
    const verifiedMatch = BUILTIN_BLUEPRINTS.find(
      (bp) =>
        bp.sourceStatus === "verified" && matchesStage(bp) &&
        norm(bp.subjectId) === subject &&
        regionMatches(region, bp.region) &&
        (zhongkaoRequested ||
          !bp.examType ||
          !input.examType ||
          norm(input.examType) === "综合试卷" ||
          norm(bp.examType) === norm(input.examType)),
    );
    if (verifiedMatch) {
      const adjusted = applyHighConfidenceAdjustments(
        cloneSectionsFromBlueprint(verifiedMatch),
        input.requirement,
      );
      return {
        sections: adjusted.sections,
        blueprintSource: {
          id: verifiedMatch.id,
          name: verifiedMatch.name,
          status: "verified",
          ...(verifiedMatch.applicableYear ? { applicableYear: verifiedMatch.applicableYear } : {}),
          ...(verifiedMatch.templateNote ? { templateNote: verifiedMatch.templateNote } : {}),
        },
        unresolvedNotes: adjusted.unresolvedNotes,
      };
    }
  }

  // Precedence 5: Incomplete spec allowed! If teacher didn't ask for a full exam blueprint
  // (e.g. "给我出一些一般过去时与过去进行时的辨析题"), keep sections empty rather than forcing a form.
  return {
    sections: [],
    unresolvedNotes: [],
  };
}
