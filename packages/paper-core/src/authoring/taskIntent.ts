import type { PaperSpec } from "./types.ts";

/** Positive signals belong to the current section. A global negative constraint still applies. */
export function taskIntent(spec: PaperSpec) {
  const req = spec.requirement || "";
  const local = spec.sections.length ? spec.sections.map(s => s.title || "").join(" ") : req;
  const quantity = /看图列式|线段图|实物(?:分组|个数)?图/.test(local);
  const drill = /口算|直接写(?:出)?得数|竖式|脱式|听写|单词拼写|词形转换|配平/.test(local);
  const other = /应用题|解决问题|证明|统计|几何|函数|阅读|实验|综合卷/.test(local.replace(/(?:不能用|不要|不用)统计图/g, ""));
  const quantityOnly = quantity && !other;
  const drillOnly = drill && !quantity && !other;
  const noDiagram = /(?:不要|不用|不含|不需要|禁止|无需|不配)(?:任何)?(?:配图|插图|图片|图示|图形|图)|纯文字(?:题|卷|试卷|练习)?(?:[，。,.、]|$)/.test(req);
  return {quantityOnly, drillOnly, diagramAllowed:!noDiagram && !drillOnly};
}
