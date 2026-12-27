import { describePlan } from "../answerPlan.ts";
import { taskIntent } from "../taskIntent.ts";
import type { MethodCard, PaperSpec, PaperSpecSummary } from "../types.ts";
import { cleanTypeLabel, methodBlock, taskScope, type UnitContext } from "./shared.ts";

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
    if (grp.hasPassage) parts.push("配 1 份完整共享材料");
    if (grp.requirements?.length) parts.push(`特别要求：${grp.requirements.join("；")}`);

    if (sec.groups.length > 1 || grp.hasPassage || grp.requirements?.length || grp.wordBankSize || grp.itemPoints?.length) {
      lines.push(`   - ${parts.join("，")}`);
    }
  }
  return lines;
}

function buildExternalDiagramHint(subject: string): string {
  const s = (subject || "").trim().toLowerCase();
  if (s === "math") {
    return "（配图软引导：系统支持线段与实物分组、几何 triangle/quadrilateral/circle/solid_geometry、函数数轴 number_line/function/conic 及统计 bar/line/pie；纯文本模式无法直出图片时，请补全点坐标、边长或数据表格使题干自洽，严禁出现悬空“如图所示”。）";
  }
  if (s === "science" || s === "zj_science" || s === "physics") {
    return "（配图软引导：系统内置受力图 force_diagram 、单灯串联 circuit、仪表 meter 与统计图，不支持复杂电路、细胞结构、光路或化学装置图；纯文本模式严禁写出悬空“如图所示/下图为”，请用清晰文字条件或纯文本数据行表达。）";
  }
  if (s === "chemistry" || s === "biology") return "实验条件与数据用文字或纯文本数据行表达，禁止引用未提供的装置或结构图。";
  if (s === "social" || s === "zj_social" || s === "geography" || s === "history") {
    return "（配图软引导：系统支持时间轴和柱状/折线/饼图，不支持地图/洋流/气压带图；纯文本模式严禁写出悬空“如图所示/读图”，请用文字或数据行完整给出条件。）";
  }
  return "";
}

function buildExternalPlainProtocol(spec: PaperSpec, unit?: UnitContext): string {
  const subject = spec.subject;
  const scope = unit ? "本段" : "全卷";
  const isStemFormulaSubject =
    subject === "math" ||
    subject === "science" ||
    subject === "zj_science" ||
    subject === "physics" ||
    subject === "chemistry";
  const mathFormulaHint = isStemFormulaSubject ? "，数学公式用 $ 包围" : "";
  const {diagramAllowed, quantityOnly} = taskIntent(spec);
  const diagHint = !diagramAllowed ? "" : quantityOnly
    ? "用可数的圆点分组或标注已知量的线段表示关系，纯文本中不能只写“如图”或用统计图替代。"
    : buildExternalDiagramHint(subject);
  return [
    "【四、纯文本输出格式（严禁输出 JSON、Markdown 表格或代码围栏）】",
    "1. 直接输出纯文本试卷，不要开场白，不要解释你的出题思路，不要使用 ``` 代码围栏。",
    "2. 首行写「标题：卷名」。每个大题另起一行写「大题：名称 | 中文题型名 | 每题分值」（同一大题内各小题分值不等时，填第一题或默认单题分值，严禁填整大题总分），下一行写「说明：作答要求」。",
    `3. ${scope}小题从 1. 连续编号（写作题也必须带题号）；同一大题内各小题分值不等时，须在题号后按蓝图分值写「（本题N分）」（如「题号. （本题N分）...」）或紧跟下一行写「分值：N」；每道题的题干、选项（如有，按字母逐行）、答案：、解析：各起一行；写作或主观大题另起一行写「评分：要点1；要点2」。`,
    `4. 共享材料或语篇填空用单独的「材料：」「材料结束」包住原文，该篇小题全部结束后另起一行写「组结束」。多空答案用 | 分隔${mathFormulaHint}。`,
    ...(!spec.sections.length && spec.subject === "english" ? describePlan(spec.requirement, false) : []),
    `5. ${scope}最后一题写完后，单独另起一行输出：试卷结束`,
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
  unit?: UnitContext,
): string {
  const parts = [taskScope(spec, unit)];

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
        summary.totalQuestions !== null ? `${unit ? "本段" : "全卷"}共 ${summary.totalQuestions} 小题` : "",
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

  parts.push(methodBlock(spec, methods), buildExternalPlainProtocol(spec, unit));
  return parts.filter(Boolean).join("\n\n");
}
