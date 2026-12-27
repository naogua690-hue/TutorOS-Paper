import { describePlan } from "../answerPlan.ts";
import { SECTION_TYPE_OPTIONS } from "../../constants.ts";
import { taskIntent } from "../taskIntent.ts";
import type { MethodCard, PaperSpec, PaperSpecSummary } from "../types.ts";
import { cleanTypeLabel, methodBlock, taskScope, type UnitContext } from "./shared.ts";

function buildApiDiagramGuidance(spec: PaperSpec): string {
  const {subject} = spec;
  const {quantityOnly, diagramAllowed} = taskIntent(spec);
  if (!diagramAllowed) return "";
  const quantity = '看图列式在题目上附 diagram，线段图 {"kind":"segment","mode":"sum","labels":["已完成","剩余"],"values":[45,60],"unit":"米"}（比差用 difference）。整数倍线段图 kind=segment、mode=multiple。求几倍用 unknown="ratio" 和 values=[两项实际数量]；已知倍数求大数只传 base=小数值、factor=倍数，labels 先小后大，省略 values。两种均须给 labels 和 unit。实物分组 {"kind":"objects","labels":["甲","乙"],"values":[6,12]}。只传已知数，不得用统计图替代。';
  if (quantityOnly) return quantity;
  const s = (subject || "").trim().toLowerCase();
  if (s === "math") {
    return [
      "【按题意配图】仅依赖图示的题写 diagram JSON，按教师指定图型，不按分值凑数。可选 kind：triangle、quadrilateral、circle、number_line、function、conic、solid_geometry、force_diagram、segment、objects、bar、line、pie（几何图严禁提前标出待证结论；严禁出现“如图所示”却漏写 diagram 字段）。示例：",
      '   - 几何：{"kind":"triangle","construct":{"type":"isosceles_triangle","base":6,"height":5},"labels":["A","B","C"],"derived_points":[{"name":"D","kind":"midpoint","of":"BC"}],"extra_segments":["AD"]}',
      '   - 函数：{"kind":"function","expression":"2*x - 1","x_range":[-3,4],"y_range":[-4,5],"points":[{"x":0,"y":-1,"label":"B"},{"x":2,"y":3,"label":"A"}]}',
      '   - 数轴：{"kind":"number_line","range":[-4,5],"interval":[-1,3,false,true]}',
      quantity,
      '   - 统计：{"kind":"bar","labels":["甲","乙","丙"],"values":[12,18,9],"y_label":"人数"}',
    ].join("\n");
  }
  if (s === "science" || s === "zj_science" || s === "physics") {
    return [
      "【按题意配图】力学、实验数据、仪表或单灯串联题按需写 diagram JSON。可选 kind：force_diagram、line、bar、pie、meter（min、max、value、unit）、circuit（单灯串联，closed 布尔值）、triangle、quadrilateral、circle、number_line、function。摩擦方向未知时禁止添加摩擦箭头。不支持电路图自动布线（复杂多支路电路）、光路/透镜装置图或化学实验装置图：严禁为其写出“如图所示/下图为”等悬空引图语，须改写为自洽文字或 Markdown 表格。",
      '   - 受力图示例：{"kind":"force_diagram","scene":"incline","angle":30,"forces":[{"label":"G","angle":-90},{"label":"N","angle":120},{"label":"f","angle":30}]}',
      '   - 数据折线/柱状图示例：{"kind":"line","labels":["0s","2s","4s","6s"],"values":[0,4,8,12],"y_label":"路程/m"}',
    ].join("\n");
  }
  if (s === "biology" || s === "chemistry") {
    return "实验数据可用 diagram 的 bar、line、pie（labels 与 values 对齐）。实验装置或结构图用真实材料或完整文字条件，勿让统计图替代结构图。";
  }
  if (s === "english") {
    return [
      "【材料配图】应用文阅读（如海报、票据、活动日程、统计图表）鼓励附 diagram JSON 对象，可用 kind：ticket（填写 event、date、time、seat、price 字符串）、bar、line、pie。",
    ].join("\n");
  }
  if (s === "social" || s === "zj_social" || s === "geography" || s === "history") {
    return [
      "【按题意配图】史料年代或统计材料按需提供 diagram JSON：历史时间轴用 timeline（events 按时间递增列 2–6 项，每项含 year 和 label，年代可写“19世纪60年代”），统计趋势或占比用 bar、line、pie。不支持政区地图、洋流、气压带图：严禁写出“如图所示/读图”等悬空引图语，须改写为文字情境或 Markdown 表格。",
      '   - 统计示例：{"kind":"bar","labels":["2020","2022","2024"],"values":[120,165,210],"y_label":"亿元"}',
      '   - 时间轴示例：{"kind":"timeline","events":[{"year":"1919","label":"五四运动"},{"year":"1921","label":"中共一大"},{"year":"1949","label":"新中国成立"}]}',
    ].join("\n");
  }
  return "";
}

function apiContract(spec: PaperSpec, unit?: UnitContext): string {
  const scope = unit ? "本段" : "全卷";
  const types = new Set(spec.sections.map(s => s.type));
  const needs = (type: string, clue: RegExp) => types.size ? types.has(type) : clue.test(spec.requirement);
  const passage = spec.sections.some(s => s.groups.some(g => g.hasPassage)) || (!types.size && !taskIntent(spec).drillOnly);
  return [
    "【四、JSON 输出契约】",
    "仅返回一个对象，含 target（count, points, minutes）、title（整卷标题）、sections 数组。",
    "每个 section 含 name（不含序号）、type（题型代码）、points（默认单小题分值，严禁填整大题总分）、instruction（学生作答要求）、questions 数组。",
    !types.size && "可用题型代码：" + SECTION_TYPE_OPTIONS.map(t => t.value).join("、") + "。",
    passage && "共享材料写入 passage，每篇独立一个 section，同一大题沿用同名，篇名可加括号后缀。",
    needs("word_bank", /选词填空/) && "备选词在 word_bank 字符串数组中列一次，勿在 passage 复印。",
    "每题含 stem（不加题首序号）、answer（多空用 | 分隔）、explanation。可选数值字段 points（同一大题内各小题分值不等时必填）。选择附 options 字符串数组（不带字母前缀），主观题另附 rubric 字符串数组。",
    `target.count 等于${scope}小题数，target.points 等于${scope}逐题（question.points ?? section.points）之和。JSON 字符串内引语使用单引号或转义 \\\"。`,
    (needs("reading", /材料分析|多问|小问/) || needs("solution", /综合解答|分步推导/) || types.has("experiment")) &&
      spec.subject !== "english" && "一题含多个计分小问时，stem 只写共用题干，subparts 按序写 {stem,points}，各问合计等于整题分值。answer 依次用 | 分隔，rubric 按小问编号列出。",
    ...(!types.size && spec.subject === "english" ? describePlan(spec.requirement, true) : []),
    (spec.subject !== "english" || needs("reading", /阅读|票据|图表/)) && buildApiDiagramGuidance(spec),
  ].filter(Boolean).join("\n");
}

/**
 * Render the API-path user prompt directly from the exact same PaperSpec + MethodCards
 * as external.ts — zero string-stripping hacks and zero duplicate legacy rules.
 * Pairs with backend/generation/prompts.py's slimmed-down SYSTEM_BASE_V2 (role + JSON + diagram protocol).
 */
export function renderApiPrompt(
  spec: PaperSpec,
  summary: PaperSpecSummary,
  methods: MethodCard[],
  unit?: UnitContext,
): string {
  const parts = [taskScope(spec, unit)];

  if (summary.targetTotalConflict) {
    parts.push("教师总分优先，取消冲突的默认结构，按教师要求重新分配分值。目标总分：" + spec.targetTotal + " 分。");
  } else if (spec.sections.length > 0) {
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
          grp.hasPassage ? "独立共享材料（passage）" : "",
          grp.requirements?.length ? `要求：${grp.requirements.join("；")}` : "",
        ]
          .filter(Boolean)
          .join("，");
        bpLines.push(`   - ${gDesc}`);
      }
    }
    parts.push(bpLines.join("\n"));
  }

  parts.push(methodBlock(spec, methods), apiContract(spec, unit));
  return parts.filter(Boolean).join("\n\n");
}

/** Switch only the generated protocol. Preserve the teacher's edits, including trailing notes. */
export function apiFromEditedDraft(full: string, original: string, spec: PaperSpec): string {
  const marker = "\n\n【四、纯文本输出格式";
  const start = original.lastIndexOf(marker);
  if (start < 0 || full.includes("【四、JSON 输出契约】")) return full;
  const protocol = original.slice(start);
  const at = full.lastIndexOf(protocol);
  const replacement = "\n\n" + apiContract({...spec, sections:[]});
  if (at >= 0) return full.slice(0,at) + replacement + full.slice(at + protocol.length);
  const changed = full.lastIndexOf(marker);
  if (changed < 0) return full + replacement;
  // Keep nonstandard lines if the teacher also edited the output section.
  const generated = new Set(protocol.split("\n"));
  const notes = full.slice(changed).split("\n").filter(line=>line && !generated.has(line));
  return [full.slice(0,changed), ...notes].join("\n") + replacement;
}
