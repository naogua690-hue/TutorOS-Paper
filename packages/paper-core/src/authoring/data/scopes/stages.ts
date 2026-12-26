import { normalizeAuthoringSubject } from "../../resolveBlueprint.ts";

export type EducationStage = "primary" | "junior" | "senior";

export const STAGE_LABELS: Record<EducationStage, string> = {
  primary: "小学（1–6年级）",
  junior: "初中（7–9年级）",
  senior: "高中（10–12年级）",
};

export interface StageCeilingRule {
  stage: EducationStage;
  stageLabel: string;
  notes: string[];
  forbiddenTopics: string[];
}

function detectStageInText(text: string): EducationStage | null {
  const s = (text || "").trim();
  if (!s) return null;

  // Senior high (grades 10-12)
  if (/(?:高中|高一|高二|高三|十年级|十一年级|十二年级|(?<!\d)1[012]年级|高考)/.test(s)) {
    return "senior";
  }

  // Junior high (grades 7-9)
  if (
    /(?:[七八九][上下]|初中|初一|初二|初三|七年级|八年级|九年级|(?<!\d)[789]年级|(?<![0-9A-Za-z])[789][上下](?![0-9])|中考)/.test(
      s,
    )
  ) {
    return "junior";
  }

  // Primary school (grades 1-6)
  if (
    /(?:[一二三四五六][上下]|小学|一年级|二年级|三年级|四年级|五年级|六年级|(?<!\d)[1-6]年级|小[一二三四五六]|小升初)/.test(
      s,
    )
  ) {
    return "primary";
  }

  return null;
}

/**
 * Resolve broad education stage (primary 1-6 / junior 7-9 / senior 10-12).
 * Prioritizes explicit input.grade so forbidden cross-stage mentions in requirement never hijack stage.
 */
export function resolveEducationStage(
  grade?: string,
  requirement?: string,
): EducationStage | null {
  const fromGrade = detectStageInText(grade || "");
  if (fromGrade) return fromGrade;
  return detectStageInText(requirement || "");
}

const STAGE_FORBIDDEN_BY_SUBJECT: Record<EducationStage, Record<string, string[]>> = {
  primary: {
    math: [
      "负数四则运算与有理数乘方",
      "一元一次方程组与一元二次方程",
      "一次函数、反比例函数与二次函数",
      "全等三角形与相似三角形几何证明",
      "勾股定理与锐角三角函数",
    ],
    english: [
      "被动语态（be + done）",
      "现在完成时与过去完成时",
      "定语从句与复杂复合句",
      "虚拟语气",
      "初高中超纲词汇",
    ],
    chinese: [
      "初中及以上课内文言文与古诗默写",
      "议论文三要素深度论证套路",
      "高阶文学批评术语",
    ],
    science: [
      "初中欧姆定律与串并联电路定量计算",
      "化学方程式配平与定量计算",
      "浮力阿基米德原理定量计算",
      "酸碱盐反应推断与遗传概率计算",
    ],
    social: [
      "初中历史专题史论与中考材料分析套路",
      "初中宪法专章与九年级国情国策深层专题",
    ],
    default: [
      "初中阶段核心超纲知识点与公式定理",
      "高中阶段核心超纲知识点与抽象推理模型",
    ],
  },
  junior: {
    math: [
      "高中集合与基本不等式",
      "高中指数函数/对数函数/幂函数",
      "高中数列与导数",
      "高中平面向量与圆锥曲线",
    ],
    english: [
      "高中虚拟语气",
      "高中倒装句与强调句",
      "独立主格结构",
      "高中超纲词汇",
    ],
    chinese: [
      "高中课内文言文与古诗词默写",
      "高考新材料任务驱动型作文高阶审题要求",
      "高中整本书名著深度专题",
    ],
    science: [
      "高中物理运动学公式与牛顿第二定律定量计算（F=ma）",
      "高中动量守恒与闭合电路欧姆定律",
      "高中化学物质的量（mol）与离子反应/氧化还原配平",
      "高中生物减数分裂与DNA复制转录翻译定量机制",
    ],
    physics: [
      "高中匀变速直线运动位移公式与v-t图像定量推演",
      "牛顿第二定律定量计算（F=ma）与受力正交分解",
      "动量守恒定律与闭合电路欧姆定律",
      "高中电场磁场与洛伦兹力模型",
    ],
    chemistry: [
      "高中物质的量（mol）与阿伏伽德罗常数计算",
      "氧化还原反应电子转移配平",
      "离子方程式与电离水解平衡",
      "有机化学官能团系统命名与反应机理",
    ],
    biology: [
      "高中减数分裂与受精作用分子细节",
      "DNA复制、转录与翻译分子机制",
      "孟德尔自由组合定律复杂概率计算",
      "高中内环境稳态与免疫调节机制",
    ],
    social: [
      "高中思想政治哲学唯物辩证法体系",
      "高中市场经济供求曲线与宏观调控模型",
      "高中历史选择性必修制度史专题",
    ],
    history: [
      "高中中外历史纲要深度史学争鸣",
      "高中选择性必修制度史与史料实证高阶考法",
    ],
    geography: [
      "高中大气环流与洋流定量形成机制",
      "高中黄赤交角与地球运动定量计算",
      "高中区位理论高阶模型",
    ],
    default: [
      "高中阶段超纲知识点与公式定理",
      "大学阶段专业概念",
    ],
  },
  senior: {
    math: [
      "大学微积分（洛必达法则/泰勒展开/多元微积分）作为必用解法",
      "线性代数矩阵特征值与空间解析几何大学内容",
      "数学竞赛专属超纲定理作为必用前置",
    ],
    physics: [
      "大学普通物理微积分推导与拉格朗日力学",
      "麦克斯韦方程组微分形式与相对论定量推导",
    ],
    chemistry: [
      "大学物理化学热力学定量推导与量子化学轨道计算",
      "大学有机合成复杂机理",
    ],
    biology: [
      "大学分子生物学信号通路与生物化学代谢定量动力学",
    ],
    english: [
      "大学专业英语（TEM-8/GRE）生僻学术词汇",
      "超纲语言学专业术语",
    ],
    chinese: [
      "大学中文系文献学/训诂学专业考法",
      "纯学术论文写作范式",
    ],
    default: [
      "大学本科专业课程超纲知识点",
      "竞赛专属超纲定理与方法",
    ],
  },
};

const STAGE_NOTES: Record<EducationStage, string> = {
  primary:
    "知识范围与思维难度严格控制在义务教育小学阶段（1–6年级）课标内，严禁跨学段超纲引入初中及高中知识点。",
  junior:
    "知识范围严格控制在义务教育初中阶段（7–9年级）课标与中考边界内，严禁跨学段超纲引入高中知识点与大学概念。",
  senior:
    "知识范围严格控制在普通高中课程标准（10–12年级）与高考要求边界内，严禁跨学段超纲引入大学本科或竞赛专属定理作为必用前置。",
};

/**
 * L1 universal cross-stage hard ceiling rule.
 * Automatically kicks in whenever a fine-grained L2 unit card is absent (primary 1-6, senior 10-12,
 * or junior-high subjects/grades without a semester card).
 */
export function resolveStageCeiling(
  subjectId?: string,
  grade?: string,
  requirement?: string,
): StageCeilingRule | null {
  const stage = resolveEducationStage(grade, requirement);
  if (!stage) return null;

  const subject = normalizeAuthoringSubject(subjectId);
  const subjectMap = STAGE_FORBIDDEN_BY_SUBJECT[stage];
  const forbidden = subjectMap[subject] ?? subjectMap.default;

  return {
    stage,
    stageLabel: STAGE_LABELS[stage],
    notes: [STAGE_NOTES[stage]],
    forbiddenTopics: [...forbidden],
  };
}
