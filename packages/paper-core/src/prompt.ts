import { getSectionTypeLabel, getSubjectLabel } from "./constants.ts";
import type { AiPromptOptions, AiPromptSectionSpec } from "./types.ts";

export interface AiBlueprintPreset {
  id: string;
  label: string;
  subjectIds: string[];
  sections: AiPromptSectionSpec[];
}

export const AI_BLUEPRINT_PRESETS: AiBlueprintPreset[] = [
  {
    id: "math_quiz",
    label: "随堂小测（4选+2填+2解）",
    subjectIds: ["math", "physics", "chemistry", "zj_science", "general"],
    sections: [
      { sectionType: "choice", count: 4, scoreEach: 4 },
      { sectionType: "fill", count: 2, scoreEach: 4 },
      { sectionType: "solution", count: 2, scoreEach: 10 },
    ],
  },
  {
    id: "english_reading_pack",
    label: "英语读写练（阅读4+语填5+写作1）",
    subjectIds: ["english"],
    sections: [
      { sectionType: "reading", count: 4, scoreEach: 2 },
      { sectionType: "grammar", count: 5, scoreEach: 1.5 },
      { sectionType: "writing", count: 1, scoreEach: 15 },
    ],
  },
  {
    id: "humanities_quiz",
    label: "文科综合（4选+2简答）",
    subjectIds: ["chinese", "zj_social"],
    sections: [
      { sectionType: "choice", count: 4, scoreEach: 3 },
      { sectionType: "short_answer", count: 2, scoreEach: 8 },
    ],
  },
];

function cleanSectionLabel(sectionType: string, customTitle?: string): string {
  if (customTitle && customTitle.trim()) return customTitle.trim();
  return getSectionTypeLabel(sectionType).replace(/\s*\([^)]+\)\s*$/, "");
}

function defaultScoreForType(sectionType: string): number {
  switch (sectionType) {
    case "choice":
      return 3;
    case "reading":
      return 2;
    case "cloze":
    case "grammar":
    case "word_bank":
      return 1.5;
    case "writing":
      return 15;
    case "solution":
    case "calculation":
      return 8;
    default:
      return 4;
  }
}

export const teachingModes = {
  随堂小测: {
    hint: "短时间查掌握，每题只测一个关键点，方便当堂订正。",
    goal: "围绕刚讲完的核心点出独立短题，每题只考一个易错点，题干简洁，解析写清错因。"
  },
  专项训练: {
    hint: "紧扣一个难点，先辨别易混项，再换情境独立运用。",
    goal: "围绕同一难点设计易混对比练习与新情境迁移题，改变判断条件，不要只换数字或人名。"
  },
  错题变式: {
    hint: "贴原题，保留考点，换条件再试一次。",
    goal: "未提供原题或具体错例时先请老师补充。只输出新题，不把原题抄进试卷；保留核心考点与易错步骤，重新设计情境和条件。"
  },
  基础补弱: {
    hint: "降低无关词汇与计算负担，题干清楚，由易到难。",
    goal: "聚焦最核心的基础动作，减少生词和无关计算，按基础巩固到独立完成的梯度排题；不要在学生题面写中文教学提示。"
  },
  考前复习: {
    hint: "串起考试范围，重点覆盖易混点和常丢分处。",
    goal: "按给定考试范围交错考查关键点与易混条件，安排适量跨点迁移题，解析点明得分要点。不要自称当地真题。"
  },
  综合试卷: {
    hint: "统筹知识覆盖、题型、分值和时间，形成完整试卷。",
    goal: "组织成可直接施测的完整试卷，合理分配题型、分值与难度梯度，题间互不泄题；核实各大题题数乘分值之和等于总分。"
  }
} as const


export const outputGuide = [
  "【四、严格输出协议】",
  "只输出纯文本，不要代码围栏、不要开场白或总结。",
  "首行写“标题：卷名”。每大题另起一行写“大题：名称 | 题型代码 | 每题分值”，下一行写“说明：作答要求”。",
  "全卷从 1. 连续编号；每道题的题干、答案：、解析：各起一行，续行缩进两个空格。若有选项，逐行用字母和句点标注。",
  "共享材料才用单独的“材料：”“材料结束”包住原文，相关题后写“组结束”。多空答案用 | 分隔，公式用 $ 包围。",
  "信息不足以确定考点或要求变式却缺原题时，只发一个简明问题，等老师答复后再输出试题。"
].join("\n");

function formatAnchor(context: string[]): string {
  if (context.includes("学科：英语")) {
    return [
      "【三、极简好题示范锚点】",
      "按以下结构与质量输出（仅为格式示范，不要照抄此题）：",
      "标题：动词时态对比练习",
      "大题：动词填空 | grammar | 2",
      "说明：用括号内动词的适当形式填空。",
      "1. When I ____ (arrive) at the station, my friend ____ (wait) for me at the gate.",
      "答案：arrived | was waiting",
      "解析：到达车站是短暂动作，用一般过去时；朋友当时正在等待，用过去进行时。",
    ].join("\n");
  }
  if (context.includes("学科：数学")) {
    return [
      "【三、极简好题示范锚点】",
      "按以下结构与质量输出（仅为格式示范，不要照抄此题）：",
      "标题：一元一次方程小练",
      "大题：填空题 | fill | 4",
      "说明：直接写出结果。",
      "1. 解方程 $2x - 3 = 7$，得 $x =$ ____。",
      "答案：5",
      "解析：移项得 $2x = 10$，两边除以 2 得 $x = 5$；代回左边得 $2\\times 5 - 3 = 7$，成立。",
    ].join("\n");
  }
  if (context.includes("学科：语文")) {
    return [
      "【三、极简好题示范锚点】",
      "按以下结构与质量输出（仅为格式示范，不要照抄此题）：",
      "标题：古诗文默写小练",
      "大题：填空题 | fill | 2",
      "说明：补写空缺处的名句。",
      "1. 海内存知己，____。（王勃《送杜少府之任蜀州》）",
      "答案：天涯若比邻",
      "解析：注意“涯”“若”“邻”字形，不要写成错别字。",
    ].join("\n");
  }
  return [
    "【三、极简好题示范锚点】",
    "按以下结构与质量输出（仅为格式示范，不要照抄此题）：",
    "标题：随堂巩固练习",
    "大题：填空题 | fill | 2",
    "说明：根据题意完成填空。",
    "1. （完整清晰的题干，空位用 ____ 标记）",
    "答案：（与解析一致的最终答案）",
    "解析：（简明指出依据或关键步骤）",
  ].join("\n");
}

function subjectRedlines(context: string[]): string[] {
  const rules = [
    "【二、学科实操硬红线】",
    "1. 题量硬约束：指定 N 道题就严格输出 N 个独立小题，连续编号 1. ~ N.，严禁把 1 道题膨胀成多句多空的大题组，严禁另加题。",
    "2. 题面纯净：学生题面只保留作答所需内容，严禁把答案、解析或解题步骤写进题干。",
    "3. 核对一致：每题答案须与解析结论完全一致；选择题须保证唯一正确且选项彼此独立。",
  ];
  if (context.includes("学科：英语")) {
    rules.push(
      "4. 英语硬红线：题干必须是完整、自然的英文语境；严禁在学生题面或大题说明中写中文教学提示（如“提示：圈主语→想be动词”或直接点名目标时态）。",
      "5. 语篇与填空：短文阅读与完形必须写足连贯自然的完整语篇，严禁写成提纲式短段；语法填空允许填完整动词短语，教师未要求时严禁擅自加“每空一词”。",
    );
  }
  if (context.includes("学科：数学")) {
    rules.push(
      "4. 数学硬红线：逐题独立重算并回代核对符号、单位、取值范围与方程解；分式写 \\frac{分子}{分母}，公式用 $ 包围。",
    );
  }
  if (context.includes("学科：语文")) {
    rules.push(
      "4. 语文硬红线：现代文与古诗文保留自然段或诗行换行，不预编段号；写作题写明情境与字数要求，范文只放答案栏。",
    );
  }
  if (context.some((c) => ["学科：物理", "学科：化学", "学科：科学"].includes(c))) {
    rules.push(
      "4. 理科硬红线：量符号用数学斜体，单位和化学式元素用 \\mathrm 正体；计算题给足常数与单位，结论不超出已知条件。",
    );
  }
  if (context.includes("学科：社会")) {
    rules.push(
      "4. 社会硬红线：材料给足具体事实与年份，小问逐条列出；参考答案按小问写明关键词和采分点。",
    );
  }
  return rules;
}

export function teachingBrief(requirement: string, context: string[], reference = "") {
  const cleanContext = context.filter(Boolean);
  return [
    "【一、需求锁定】",
    "原创一份学生能直接作答的练习。教师明确要求优先于模式建议，未指定的题型按目标选择。",
    "仅在缺少必要信息（如要求变式却未附原题、或只给单元编号无法确定知识点）时先用一句话向老师确认，否则直接出题。",
    ...cleanContext,
    reference.trim() && "【参考原题 / 素材】\n" + reference.trim(),
    requirement.trim() && "【本次教师原话，最高优先】" + requirement.trim(),
    "",
    ...subjectRedlines(cleanContext),
    "",
    formatAnchor(cleanContext),
  ].filter((line): line is string => typeof line === "string").join("\n").replace(/\n{3,}/g, "\n\n").trim();
}

export function externalPrompt(brief: string) {
  return brief + "\n\n" + outputGuide.replace("题型代码", "中文题型名，不确定填 general");
}

export function preciseBrief(options: AiPromptOptions) {
  const {subjectId,grade,topic,difficulty,questionCount,sectionType,mode,sections}=options;
  const plan=mode==="blueprint" ? sections??[] : [];
  const details=[
    grade,topic,difficulty,
    mode==="adapt"?"按原题核心考点设计变式，严禁照抄原题数值或原句。":"",
    mode!=="blueprint"&&sectionType?cleanSectionLabel(sectionType):"",
    mode!=="blueprint"&&questionCount?"共输出 "+questionCount+" 题":"",
    ...plan.map(s=>cleanSectionLabel(s.sectionType,s.title)+" "+s.count+" 题"+(s.scoreEach!=null?"，每题 "+s.scoreEach+" 分":"")),
    plan.length?"共 "+plan.reduce((sum,s)=>sum+s.count,0)+" 题":"",
  ].filter(Boolean).join("，");
  return teachingBrief(options.extraRequirements??"",[subjectId!=="general"?"学科："+getSubjectLabel(subjectId):"",details],mode==="adapt"?options.referenceMaterial:"");
}

export function buildAiQuestionPrompt(options: AiPromptOptions): string {
  const brief=preciseBrief(options);
  const specs:AiPromptSectionSpec[]=options.mode==="blueprint"?options.sections??[]:
    options.sectionType&&options.questionCount?[{sectionType:options.sectionType,count:options.questionCount}]:[];
  if(!specs.length)return externalPrompt(brief);
  const lines=[brief,outputGuide];
  if(options.topic)lines.push("标题："+(options.grade||"")+getSubjectLabel(options.subjectId)+options.topic+"练习卷");
  let n=1;
  for(const spec of specs){
    const type=spec.sectionType;
    lines.push("大题："+cleanSectionLabel(type,spec.title)+" | "+type+" | "+(spec.scoreEach??defaultScoreForType(type)));
    if(type==="word_bank")lines.push("材料：","备选词：<词表>","<正文>","材料结束");
    lines.push(n+". （主题干，按实际题型作答）");
    if(type==="word_bank")lines.push("组结束");
    n+=spec.count;
  }
  return lines.join("\n");
}
