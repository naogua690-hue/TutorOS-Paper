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

export const outputGuide = [
  "只输出纯文本。标题：卷名。每大题另起一行写“大题：名称 | 题型代码 | 每题分值”，下一行写“说明：作答要求”。",
  "全卷从 1. 连续编号，每道题的题干、答案：、解析：各起一行，续行缩进两个空格。若有选项，逐行用字母和句点标注。",
  "共享材料才用单独的“材料：”“材料结束”包住原文，相关题后写“组结束”。公式用 $ 包围。"
].join("\n");

export function teachingBrief(requirement:string, context:string[], reference="") {
  return [
    "按老师的教学目标原创练习。保留明确的范围和限制，其他安排由你根据学生和时间决定。逐题用答案回填核对作答要求，附简明解析。不额外限制词数或答题形式。",
    "若缺少关键教材信息会改变考点，只问一个必要的问题。不要根据地区或单元编号猜教材。",
    ...context.filter(Boolean),
    requirement.trim() && "教师原话："+requirement.trim(),
    reference.trim() && "【参考原题 / 素材】\n"+reference.trim(),
  ].filter(Boolean).join("\n");
}

export function externalPrompt(brief:string) {
  return brief+"\n"+outputGuide.replace("题型代码","中文题型名，不确定填 general");
}

export function preciseBrief(options: AiPromptOptions) {
  const {subjectId,grade,topic,difficulty,questionCount,sectionType,mode,sections}=options;
  const plan=mode==="blueprint" ? sections??[] : [];
  const details=[
    subjectId!=="general"?getSubjectLabel(subjectId):"",grade,topic,difficulty,
    mode==="adapt"?"按原题核心考点设计变式，严禁照抄原题数值或原句。":"",
    mode!=="blueprint"&&sectionType?cleanSectionLabel(sectionType):"",
    mode!=="blueprint"&&questionCount?"共输出 "+questionCount+" 题":"",
    ...plan.map(s=>cleanSectionLabel(s.sectionType,s.title)+" "+s.count+" 题"+(s.scoreEach!=null?"，每题 "+s.scoreEach+" 分":"")),
    plan.length?"共 "+plan.reduce((sum,s)=>sum+s.count,0)+" 题":"",
  ].filter(Boolean).join("，");
  return teachingBrief(options.extraRequirements??"",[details],mode==="adapt"?options.referenceMaterial:"");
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
