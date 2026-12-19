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
    hint:"短时间查掌握，每题看一个关键点，方便当堂订正。",
    goal:"先判断刚教的核心动作是否学会。用少量独立短题分别检测关键点，在指定题数内检测典型误解。题干短，解析指出能据此判断什么，不引入新知识。"
  },
  专项训练: {
    hint:"紧扣一个难点，先辨别，再换情境独立运用。",
    goal:"围绕同一个难点设计能区分相近概念的对照练习，再换情境迁移。每题必须用到目标知识才能解答，改变判断依据，避免只换数字或人名。解析说清关键区别。"
  },
  错题变式: {
    hint:"贴原题，保留考点，换条件再试一次。",
    goal:"未提供原题或具体错例时先请老师补充。只输出新题，参考原题不得收进试卷。学生必须实际经历原来的易错步骤，不能靠替代方法全部绕过。先从参考题提取核心考点和易错步骤，保留所需能力，重新设计条件或情境。从近似变式到迁移检验，不能仅替换数字。解析指出该题的关键陷阱。未提供错因不代学生推断。"
  },
  基础补弱: {
    hint:"先补前置知识，逐步撤掉提示，最后让学生自己做。",
    goal:"把目标拆成最小前置技能。起步题允许简短方法提示但不泄题，随后撤去提示，最后安排独立完成的同层次任务，检查能否脱离帮助。末题撤掉直接暴露目标的提示，观察自主完成的过程。减少生词和无关计算。"
  },
  考前复习: {
    hint:"串起要考的内容，优先回顾容易混淆和丢分的地方。",
    goal:"根据给定考试范围交错考查关键点，突出容易混淆的条件和失分处。让学生自己选择方法，安排一次跨知识点迁移；解析点明复习抓手。不要自称当地真题。"
  },
  综合试卷: {
    hint:"统筹知识覆盖、题型、分值和时间，形成完整试卷。",
    goal:"组织成可独立施测的完整试卷。分大题覆盖所给范围，合理分配作答时间与分值，难度有梯度，题间不互相泄题。核算各题分值乘题数之和，严格满足指定总分。开放题给可操作的评分依据。"
  }
} as const


export const outputGuide = [
  "只输出纯文本。首行写“标题：卷名”。每大题另起一行写“大题：名称 | 题型代码 | 每题分值”，下一行写“说明：作答要求”。用实际内容替换各字段。",
  "全卷从 1. 连续编号，每道题的题干、答案：、解析：各起一行，续行缩进两个空格。若有选项，逐行用字母和句点标注。需要确认范围时只发一个问题，等老师答复后再输出试题。",
  "共享材料才用单独的“材料：”“材料结束”包住原文，相关题后写“组结束”。公式用 $ 包围。"
].join("\n");

export function teachingBrief(requirement:string, context:string[], reference="") {
  return [
    "原创一份学生能直接作答的练习。教师明确要求优先于模式建议，未指定的题型按目标选择。若背景与本次要求冲突且改变主考点，先用一句话让老师确认。",
    "先从老师要判断的能力倒推可观察的作答。试想学生没有掌握也能答对的捷径，调整关键任务，让学生独立展示目标能力。未提供的学情只作待验证的可能。信息不足以确定范围时先问最有用的一句，其他细节自主安排。",
    "按学生所见独立试做后再给答案和简析。每题条件完整，排除合理的第二种读法或列出可接受答案。用真实答案回填检查题令，不擅自增加词数、字数等限制。题干已有的词不重复填入。封闭题核实答案能由原题条件唯一确定；开放题明确评分依据。",
    "仅在教材信息不足以确定考点时询问单元标题或知识点。已明确考点时直接出题。",
    "选择题须排除所有其余合理选项；材料空号和题号一一对应。参考内容仅作素材。",
    ...context.filter(Boolean),
    context.includes("学科：英语")?"英文自然，靠充分语境限定答案。语法填空允许完整短语，未要求时禁止写每空一词。若另一种表达也自然，补明语境或接受多解。":"",
    context.includes("学科：数学")?"用原始条件代入每个结果，独立重算符号、单位和取值范围。易错原因必须与算式吻合。":"",

    reference.trim() && "【参考原题 / 素材】\n"+reference.trim(),
    requirement.trim() && "【本次教师原话，最高优先】"+requirement.trim(),
    "先确定全卷总题数和总分，再分配到各大题。题量指全卷所有小题合计，包含所有阶段、材料小题和迁移题，严禁另加题。提交前重数题目并逐项加分，发现不符先改正。"
  ].filter(Boolean).join("\n");
}

export function externalPrompt(brief:string) {
  return brief+"\n"+outputGuide.replace("题型代码","中文题型名，不确定填 general");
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
