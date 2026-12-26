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

function buildApiDiagramGuidance(subject: string): string {
  const s = (subject || "").trim().toLowerCase();
  if (s === "math") {
    return [
      "5. 【内置灰度 PNG 配图规范（完整试卷必须配图）】整卷（≥80分）须在几何、函数、数轴或统计题中至少配置 3–5 个 diagram JSON 对象（系统直接渲染为高清灰度 PNG）。可选 kind：triangle、quadrilateral、circle、number_line、function、conic、solid_geometry、force_diagram、bar、line、pie（几何图严禁提前标出待证结论；严禁出现“如图所示”却漏写 diagram 字段）。示例：",
      '   - 几何：{"kind":"triangle","construct":{"type":"isosceles_triangle","base":6,"height":5},"labels":["A","B","C"],"derived_points":[{"name":"D","kind":"midpoint","of":"BC"}],"extra_segments":["AD"]}',
      '   - 函数：{"kind":"function","expression":"2*x - 1","x_range":[-3,4],"y_range":[-4,5],"points":[{"x":0,"y":-1,"label":"B"},{"x":2,"y":3,"label":"A"}]}',
      '   - 数轴：{"kind":"number_line","range":[-4,5],"interval":[-1,3,false,true]}',
      '   - 统计：{"kind":"bar","labels":["甲","乙","丙"],"values":[12,18,9],"y_label":"人数"}',
    ].join("\n");
  }
  if (s === "science" || s === "zj_science" || s === "physics" || s === "chemistry") {
    return [
      "5. 【内置灰度 PNG 配图规范（完整试卷必须配图）】整卷（≥80分）须在力学受力、实验数据曲线/柱状图、仪表读数或简单串联电路题中至少配置 2–4 个 diagram JSON 对象。可选 kind：force_diagram、line、bar、pie、meter（min、max、value、unit）、circuit（单灯串联，closed 布尔值）、triangle、quadrilateral、circle、number_line、function。摩擦方向未知时禁止添加摩擦箭头。不支持电路图自动布线（复杂多支路电路）、光路/透镜装置图或化学实验装置图：严禁为其写出“如图所示/下图为”等悬空引图语，须改写为自洽文字或 Markdown 表格。",
      '   - 受力图示例：{"kind":"force_diagram","scene":"incline","angle":30,"forces":[{"label":"G","angle":-90},{"label":"N","angle":120},{"label":"f","angle":30}]}',
      '   - 数据折线/柱状图示例：{"kind":"line","labels":["0s","2s","4s","6s"],"values":[0,4,8,12],"y_label":"路程/m"}',
    ].join("\n");
  }
  if (s === "english") {
    return [
      "5. 【内置灰度 PNG 配图规范】应用文阅读（如海报、票据、活动日程、统计图表）鼓励附 diagram JSON 对象，可用 kind：ticket（填写 event、date、time、seat、price 字符串）、bar、line、pie。",
    ].join("\n");
  }
  if (s === "social" || s === "zj_social" || s === "geography") {
    return [
      "5. 【内置灰度 PNG 配图规范（完整试卷建议配图）】整卷（≥80分）须结合史料年代或经济/人口/气候统计材料至少配置 1–2 个 diagram JSON 对象：历史时间轴用 timeline（events 数组含 year 和 label），统计趋势或占比用 bar、line、pie。不支持政区地图、洋流、气压带图：严禁写出“如图所示/读图”等悬空引图语，须改写为文字情境或 Markdown 表格。",
      '   - 统计示例：{"kind":"bar","labels":["2020","2022","2024"],"values":[120,165,210],"y_label":"亿元"}',
      '   - 时间轴示例：{"kind":"timeline","events":[{"year":"1919","label":"五四运动"},{"year":"1921","label":"中共一大"},{"year":"1949","label":"新中国成立"}]}',
    ].join("\n");
  }
  return "";
}

function formatSocialMixLines(spec: PaperSpec): string[] {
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

const API_JSON_CONTRACT = [
  "【四、JSON 输出契约（严禁输出纯文本标记如「材料：」「组结束」「试卷结束」或代码围栏）】",
  "1. 仅返回一个合法 JSON 对象，顶层包含 target（{count, points, minutes}）、title、sections。",
  "2. 每个 section 含 name（不含序号）、type（英文题型代码）、points（本大题默认单小题分值；非均匀分值大题填第一问或默认分值，严禁填整大题总分）、instruction（作答要求）、questions（小题数组）；共享短文的大题每篇独立成 section 并附 passage 字符串，同属同一大题的多篇阅读（如阅读理解 A/B/C/D 篇）或综合材料题，name 须统一使用「大题名（A篇）」或相同大题名以便系统自动归入同一一级大题下。选词填空/语法填空的 section 附 passage 与 word_bank 字符串数组，其小题 stem 仅写空位题号（如 (36)____），严禁重复抄写完整短文句子。",
  "3. 每道 question 含 stem（不含题号）、answer（唯一最终答案，多空用 | 分隔）、explanation（解析依据），并支持可选数值字段 points（同一大题内各小题分值不等时必填，如解答题 [6, 6, 8, 8, 10, 10, 12, 12]）；选择题另附 options 字符串数组（不带 A./B. 前缀），写作与主观大题另附 rubric 字符串数组。",
  "4. 严格核对 target.count 等于全卷小题总数，且按逐题 question.points ?? section.points 累加的总分严格等于 target.points；JSON 字符串内引语使用单引号或转义 \\\"。",
].join("\n");

/**
 * Render the API-path user prompt directly from the exact same PaperSpec + MethodCards
 * as external.ts — zero string-stripping hacks and zero duplicate legacy rules.
 * Pairs with backend/structured.py's slimmed-down SYSTEM_BASE_V2 (role + JSON + diagram protocol).
 */
export function renderApiPrompt(
  spec: PaperSpec,
  summary: PaperSpecSummary,
  methods: MethodCard[],
): string {
  const parts: string[] = [];

  const lockLines: string[] = ["【一、本次命题规格】"];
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

  if (spec.scope?.units?.length) lockLines.push(`考查单元：${spec.scope.units.join("、")}`);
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
  lockLines.push(...formatSocialMixLines(spec));
  if (spec.referenceMaterial) {
    lockLines.push("【参考原题 / 素材】\n" + spec.referenceMaterial);
  }
  if (spec.requirement) {
    lockLines.push(`【本次教师原话（最高优先）】${spec.requirement}`);
  }
  parts.push(lockLines.join("\n"));

  if (spec.sections.length > 0) {
    const bpLines: string[] = ["【二、锁定卷面结构（必须逐项出齐）】"];
    if (summary.totalQuestions !== null || summary.totalPoints !== null) {
      bpLines.push(
        `目标总量：${summary.totalQuestions ?? "未定"} 小题，${summary.totalPoints ?? "未定"} 分`,
      );
    }
    for (let i = 0; i < spec.sections.length; i++) {
      const sec = spec.sections[i];
      const secSum = summary.sections[i];
      const secRange =
        secSum.startNo !== null && secSum.endNo !== null
          ? secSum.startNo === secSum.endNo
            ? `第 ${secSum.startNo} 题`
            : `第 ${secSum.startNo}–${secSum.endNo} 题`
          : "";
      bpLines.push(
        `${i + 1}. ${secSum.title} | type=${sec.type}（${cleanTypeLabel(sec.type)}）${secRange ? ` | ${secRange}` : ""} | 共 ${secSum.count ?? "按需"} 小题 | 共 ${secSum.points ?? "按需"} 分`,
      );
      if (sec.requirements?.length) {
        bpLines.push(`   大题要求：${sec.requirements.join("；")}`);
      }
      for (let gIdx = 0; gIdx < sec.groups.length; gIdx++) {
        const grp = sec.groups[gIdx];
        const gSum = secSum.groups[gIdx];
        const gRange =
          gSum.startNo !== null && gSum.endNo !== null
            ? gSum.startNo === gSum.endNo
              ? `第 ${gSum.startNo} 题`
              : `第 ${gSum.startNo}–${gSum.endNo} 题`
            : "";
        const gPts = grp.itemPoints?.length
          ? `分值 [${grp.itemPoints.join(", ")}]`
          : typeof grp.points === "number"
            ? `每题 ${grp.points} 分`
            : "";
        const gDesc = [
          grp.label || `题组${gIdx + 1}`,
          gRange,
          grp.count ? `${grp.count} 题` : "",
          gPts,
          grp.wordBankSize ? `备选词库 ${grp.wordBankSize} 词` : "",
          grp.hasPassage ? "独立连贯短文（JSON passage 字段）" : "",
          grp.requirements?.length ? `要求：${grp.requirements.join("；")}` : "",
        ]
          .filter(Boolean)
          .join("，");
        bpLines.push(`   - ${gDesc}`);
      }
    }
    parts.push(bpLines.join("\n"));
  }

  const hardRules: string[] = [];
  const subjLower = (spec.subject || "").trim().toLowerCase();
  if (spec.sections.length >= 2) {
    if (subjLower === "english") {
      hardRules.push(
        "[全卷通用] 主题隔离硬约束：当教师仅为某一特定大题或篇章指定主题时，其余未指定主题的大题必须各自切换不同日常、校园、人文、自然或生活话题，严禁全卷重复单一主题或高频复用同一批主题词汇；后文词汇/选词/语法填空题的答案词严禁在前文阅读或完形材料中提前原词泄露。",
      );
    } else {
      hardRules.push(
        "[全卷通用] 主题隔离硬约束（跨题防重复与防泄答）：不同大题与不同材料须覆盖不同知识点与情境，严禁跨大题或跨分段出现重复题干、重复数值或重复考点；后文填空/简答/解答题的核心答案严禁在前文题干或材料中直接泄露。",
      );
    }
    if ((summary.totalPoints ?? 0) >= 80) {
      hardRules.push(
        "[全卷通用] 难度梯度约束：整卷须体现清晰梯度（基础题约 70%、中档题约 20%、拔高/压轴题约 10%），各客观题与主观题按由易到难排列。",
      );
    }
  }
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
    const mLines: string[] = ["【三、本题卷命题硬红线与题型方法】"];
    if (hardRules.length) {
      mLines.push("硬红线：");
      hardRules.forEach((r, idx) => mLines.push(`${idx + 1}. ${r}`));
    }
    if (methodInstructions.length) {
      mLines.push("题型命题方法：");
      methodInstructions.forEach((inst) => mLines.push(`- ${inst}`));
    }
    parts.push(mLines.join("\n"));
  }

  const diagGuide = buildApiDiagramGuidance(spec.subject);
  parts.push(diagGuide ? `${API_JSON_CONTRACT}\n${diagGuide}` : API_JSON_CONTRACT);

  return parts.join("\n\n");
}
