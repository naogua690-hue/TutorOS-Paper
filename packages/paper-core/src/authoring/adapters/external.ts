import { fullPaperRules } from "./fullPaperRules.ts";
import { getSectionTypeLabel, getSubjectLabel } from "../../constants.ts";
import type { MethodCard, PaperSpec, PaperSpecSummary } from "../types.ts";

function cleanTypeLabel(type: string): string {
  if (type === "writing") return "书面表达";
  return getSectionTypeLabel(type).replace(/\s*\([^)]+\)\s*$/, "");
}

function cardScopeTag(card: MethodCard): string {
  if (card.sectionType === "*") return "[全卷通用]";
  return `[${cleanTypeLabel(card.sectionType)}]`;
}

function formatGroupSpecLine(
  spec: PaperSpec,
  secIdx: number,
  summary: PaperSpecSummary,
): string[] {
  const sec = spec.sections[secIdx];
  const secSum = summary.sections[secIdx];
  const lines: string[] = [];

  const rangePart =
    secSum.startNo !== null && secSum.endNo !== null
      ? secSum.startNo === secSum.endNo
        ? `第 ${secSum.startNo} 题`
        : `第 ${secSum.startNo}–${secSum.endNo} 题`
      : "";
  const countPart = secSum.count !== null ? `共 ${secSum.count} 小题` : "";
  const ptsPart = secSum.points !== null ? `${secSum.points} 分` : "";
  const headerMeta = [rangePart, countPart, ptsPart].filter(Boolean).join("，");

  lines.push(
    `${secIdx + 1}. ${secSum.title}（题型：${cleanTypeLabel(sec.type)}${headerMeta ? "；" + headerMeta : ""}）`,
  );
  if (sec.requirements?.length) {
    lines.push(`   大题要求：${sec.requirements.join("；")}`);
  }

  for (let gIdx = 0; gIdx < sec.groups.length; gIdx++) {
    const grp = sec.groups[gIdx];
    const gSum = secSum.groups[gIdx];
    const parts: string[] = [];
    if (grp.label) parts.push(grp.label);
    if (gSum.startNo !== null && gSum.endNo !== null) {
      parts.push(
        gSum.startNo === gSum.endNo ? `第 ${gSum.startNo} 题` : `第 ${gSum.startNo}–${gSum.endNo} 题`,
      );
    }
    if (grp.count) parts.push(`${grp.count} 小题`);
    if (grp.itemPoints?.length) {
      parts.push(`各小题分值依次为 ${grp.itemPoints.join("/")} 分`);
    } else if (typeof grp.points === "number") {
      parts.push(`每题 ${grp.points} 分`);
    }
    if (grp.wordBankSize) parts.push(`备选词库 ${grp.wordBankSize} 词`);
    if (grp.hasPassage) parts.push("配 1 篇完整连贯短文");
    if (grp.requirements?.length) parts.push(`特别要求：${grp.requirements.join("；")}`);

    if (sec.groups.length > 1 || grp.requirements?.length || grp.wordBankSize || grp.itemPoints?.length) {
      lines.push(`   - ${parts.join("，")}`);
    }
  }
  return lines;
}

function buildExternalDiagramHint(subject: string): string {
  const s = (subject || "").trim().toLowerCase();
  if (s === "math") {
    return "（配图软引导：本系统内置 11 种黑白矢量图，含几何 triangle/quadrilateral/circle/solid_geometry、函数数轴 number_line/function/conic 及统计 bar/line/pie；纯文本模式无法直出图片时，请补全点坐标、边长或数据表格使题干自洽，严禁出现悬空“如图所示”。）";
  }
  if (s === "science" || s === "zj_science" || s === "physics" || s === "chemistry") {
    return "（配图软引导：系统内置受力图 force_diagram 与统计折线/柱状/饼图等 11 类矢量图，不支持电路图/光路装置图/化学装置图；纯文本模式严禁写出悬空“如图所示/下图为”，请用清晰文字条件或纯文本数据行表达。）";
  }
  if (s === "social" || s === "zj_social" || s === "geography") {
    return "（配图软引导：系统支持柱状/折线/饼图等统计矢量图，不支持地图/洋流/气压带图；纯文本模式严禁写出悬空“如图所示/读图”，请用文字或数据行完整给出条件。）";
  }
  return "";
}

function formatExternalSocialMixLines(spec: PaperSpec): string[] {
  const s = (spec.subject || "").trim().toLowerCase();
  if (s !== "social" && s !== "zj_social") return [];
  const mix = spec.scope?.socialMix;
  const out: string[] = [];
  if (mix) {
    const segs: string[] = [];
    if (typeof mix.historyRatio === "number") segs.push(`历史 ${mix.historyRatio}%`);
    if (typeof mix.geographyRatio === "number") segs.push(`地理 ${mix.geographyRatio}%`);
    if (typeof mix.moralityRatio === "number") segs.push(`道德与法治 ${mix.moralityRatio}%`);
    if (segs.length) out.push(`史/地/道法分值比例配置：${segs.join(" ｜ ")}`);
    if (mix.scopeNote?.trim()) out.push(`史/地/道法考查范围配置：${mix.scopeNote.trim()}`);
  } else {
    out.push("史/地/道法分值比例：按本校进度与考查单元灵活均衡配置（支持教师自定义比例与范围，不写死固定配比）");
  }
  return out;
}

function buildExternalPlainProtocol(subject: string): string {
  const isStemFormulaSubject =
    subject === "math" ||
    subject === "science" ||
    subject === "zj_science" ||
    subject === "physics" ||
    subject === "chemistry";
  const mathFormulaHint = isStemFormulaSubject ? "，数学公式用 $ 包围" : "";
  const diagHint = buildExternalDiagramHint(subject);
  return [
    "【四、纯文本输出格式（严禁输出 JSON、Markdown 表格或代码围栏）】",
    "1. 直接输出纯文本试卷，不要开场白，不要解释你的出题思路，不要使用 ``` 代码围栏。",
    "2. 首行写「标题：卷名」。每个大题另起一行写「大题：名称 | 中文题型名 | 每题分值」（同一大题内各小题分值不等时，填第一题或默认单题分值，严禁填整大题总分），下一行写「说明：作答要求」。",
    "3. 全卷小题从 1. 连续编号（写作题也必须带题号）；同一大题内各小题分值不等时，须在题号后按蓝图分值写「（本题N分）」（如「题号. （本题N分）...」）或紧跟下一行写「分值：N」；每道题的题干、选项（逐行 A. B. C. D.）、答案：、解析：各起一行；写作或主观大题另起一行写「评分：要点1；要点2」。",
    `4. 共享短文或语篇填空用单独的「材料：」「材料结束」包住原文，该篇小题全部结束后另起一行写「组结束」。多空答案用 | 分隔${mathFormulaHint}。`,
    "5. 全卷最后一题写完后，单独另起一行输出：试卷结束",
    "6. 在「试卷结束」之后，另起一行只附这一句操作提示：提示：请复制「标题：」到「试卷结束」之间的全部纯文本，粘贴回 TutorOS Paper 即可自动排版生成可打印 Word/PDF 学生卷与教师卷。",
    ...(diagHint ? [diagHint] : []),
  ].join("\n");
}

/**
 * Render a clean, zero-leakage external AI prompt directly from PaperSpec + resolved MethodCards.
 */
export function renderExternalPrompt(
  spec: PaperSpec,
  summary: PaperSpecSummary,
  methods: MethodCard[],
): string {
  const parts: string[] = [];

  // Section 1: Task & Scope Lock
  const lockLines: string[] = [
    "【一、命题任务与范围锁定】",
    "请原创一份学生能直接作答的完整练习/试卷，不要自称历年真题。",
  ];
  const metaParts: string[] = [];
  if (spec.subject && spec.subject !== "general") {
    metaParts.push(`学科：${getSubjectLabel(spec.subject)}`);
  }
  if (spec.grade) metaParts.push(`年级：${spec.grade}`);
  if (spec.region) metaParts.push(`地区：${spec.region}`);
  if (spec.scope?.edition) metaParts.push(`教材：${spec.scope.edition}`);
  if (spec.mode) metaParts.push(`模式：${spec.mode}`);
  if (spec.difficulty) metaParts.push(`难度：${spec.difficulty}`);
  if (metaParts.length) lockLines.push(metaParts.join(" ｜ "));

  if (spec.scope?.units?.length) {
    lockLines.push(`考查单元：${spec.scope.units.join("、")}`);
  }
  if (spec.scope?.notes?.length) {
    for (const note of spec.scope.notes) lockLines.push(`学段边界：${note}`);
  }
  if (spec.scope?.forbiddenTopics?.length) {
    lockLines.push(`严禁超纲语法/知识点：${spec.scope.forbiddenTopics.join("、")}`);
  }
  if (spec.scope?.focusNote?.trim()) {
    lockLines.push(`重点考查备注：${spec.scope.focusNote.trim()}`);
  }
  const templateNote = spec.scope?.templateNote || spec.blueprintSource?.templateNote;
  if (templateNote) {
    lockLines.push(`参考模板说明：${templateNote}`);
  }
  lockLines.push(...formatExternalSocialMixLines(spec));
  if (spec.referenceMaterial) {
    lockLines.push("【参考原题 / 素材】\n" + spec.referenceMaterial);
  }
  if (spec.requirement) {
    lockLines.push(`【本次教师原话（最高优先）】${spec.requirement}`);
  }
  parts.push(lockLines.join("\n"));

  // Section 2: Locked Paper Blueprint (only when sections exist)
  if (summary.targetTotalConflict) {
    parts.push("教师总分优先，取消冲突的默认结构，按教师要求重新分配分值。目标总分：" + spec.targetTotal + " 分。");
  } else if (spec.sections.length > 0) {
    const bpLines: string[] = ["【二、锁定卷面结构（必须逐项出齐，严禁缩水或漏大题）】"];
    if (spec.blueprintSource) {
      const yearText = spec.blueprintSource.applicableYear
        ? `（${spec.blueprintSource.applicableYear}版参考结构）`
        : "";
      bpLines.push(`参考结构：${spec.blueprintSource.name}${yearText}`);
    }
    if (summary.totalQuestions !== null || summary.totalPoints !== null) {
      const totals = [
        summary.totalQuestions !== null ? `全卷共 ${summary.totalQuestions} 小题` : "",
        summary.totalPoints !== null ? `满分 ${summary.totalPoints} 分` : "",
      ]
        .filter(Boolean)
        .join("，");
      bpLines.push(`总量核对：${totals}（各大题题量与分值合计必须与此完全一致）`);
    }
    for (let i = 0; i < spec.sections.length; i++) {
      bpLines.push(...formatGroupSpecLine(spec, i, summary));
    }
    parts.push(bpLines.join("\n"));
  }

  // Section 3: On-demand Method Cards (strictly filtered to active subject & section types)
  const hardRules: string[] = [];
  hardRules.push(...fullPaperRules(spec));
  const methodInstructions: string[] = [];
  for (const card of methods) {
    const tag = cardScopeTag(card);
    if (card.hardRules?.length) {
      hardRules.push(...card.hardRules.map((r) => `${tag} ${r}`));
    }
    if (card.instructions?.length) {
      methodInstructions.push(...card.instructions.map((inst) => `${tag} ${inst}`));
    }
  }
  if (hardRules.length || methodInstructions.length) {
    const methodLines: string[] = ["【三、本题卷命题硬红线与题型方法】"];
    if (hardRules.length) {
      methodLines.push("硬红线：");
      hardRules.forEach((rule, idx) => methodLines.push(`${idx + 1}. ${rule}`));
    }
    if (methodInstructions.length) {
      methodLines.push("题型命题方法：");
      methodInstructions.forEach((inst) => methodLines.push(`- ${inst}`));
    }
    parts.push(methodLines.join("\n"));
  }

  // Section 4: Pure Plain-Text Output Protocol + Stop Anchor + Return Hint
  parts.push(buildExternalPlainProtocol(spec.subject));

  return parts.join("\n\n");
}
