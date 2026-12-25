import type { MediaItem, PaperDocument, Question, QuestionGroup } from "../types.ts";
import { normalizeAuthoringSubject } from "./resolveBlueprint.ts";
import type { PaperSpec, PaperSpecSummary, QualityAdvisory, TaskTierInfo } from "./types.ts";

const FIG_REF_RE =
  /(?:如图所示|如图\s*\d+|如图\s*[（(]\s*\d+\s*[）)]|如图(?:中|[甲乙丙丁])|如图(?=[，,。：:、\s]|$)|如下图(?:为|示|所示)?|下图(?:为|示|所示)?|见下图|根据下?图|右图|左图|图\s*[甲乙丙丁\d]+\s*(?:所示|中|为))/;

const NO_DIAGRAM_NEGATION_RE =
  /(?:无[须需](?:额外)?(?:配图|插图|附图|画图|看图|参考图)|不需要(?:额外)?(?:配图|插图|附图|画图)|不(?:用|必)?配图|文字描述无[须需](?:额外)?配图|纯文字(?:描述)?(?:无[须需]|不)配图|不依赖(?:配图|图示))/;

const TABLE_REF_RE =
  /(?:按表中(?:条件|数据|信息|内容)?|如下表(?:所示|数据)?|下表(?!面)(?:为|中|是|记录|给出|所示)?|见下表(?!面)|表格中|表格(?:数据|如下|所示)|据表(?!面)(?:中|可知|数据)?|根据(?:上|下|左|右)?表(?!面)(?:中|数据|信息)?|表中(?:数据|条件|信息|记录|所示))/;

const NO_TABLE_NEGATION_RE =
  /(?:无[须需](?:额外)?(?:配表|附表|列表|表格)|不需要(?:额外)?(?:配表|附表|表格)|不(?:用|必)?配表|不依赖(?:表格|附表))/;

const MD_TABLE_SEP_RE = /^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{0,}:?\s*\|?\s*$/m;
const MD_TABLE_ROW_RE = /^\s*\|[^|\n]+\|[^|\n]*$/gm;

export function stemRequiresDiagram(text: string): boolean {
  const s = String(text || "");
  if (!s || NO_DIAGRAM_NEGATION_RE.test(s)) return false;
  return FIG_REF_RE.test(s);
}

export function stemRequiresTable(text: string): boolean {
  const s = String(text || "");
  if (!s || NO_TABLE_NEGATION_RE.test(s)) return false;
  return TABLE_REF_RE.test(s);
}

function mediaHasVisual(media?: MediaItem[]): boolean {
  if (!Array.isArray(media)) return false;
  return media.some((m) => m && m.type === "image" && Boolean(m.asset_id));
}

function mediaHasTable(media?: MediaItem[]): boolean {
  if (!Array.isArray(media)) return false;
  return media.some((m) => m && m.type === "table" && Array.isArray(m.rows) && m.rows.length > 0);
}

function textHasTablePayload(text: string): boolean {
  const s = String(text || "");
  if (!s) return false;
  if (MD_TABLE_SEP_RE.test(s)) return true;
  const pipeRows = s.match(MD_TABLE_ROW_RE);
  if (pipeRows && pipeRows.length >= 2) return true;
  if (/<table/i.test(s)) return true;
  let tabRun = 0;
  for (const ln of s.split(/\r?\n/)) {
    const st = ln.trim();
    if (!st) {
      tabRun = 0;
      continue;
    }
    const cols = st.split(/\t+|\u3000+/).filter((c) => c.trim().length > 0);
    if (cols.length >= 2 && (/[\t\u3000]/.test(st))) {
      tabRun += 1;
      if (tabRun >= 3) return true;
    } else {
      tabRun = 0;
    }
  }
  return false;
}

export function hasBoundDiagram(q: Question, grp: QuestionGroup): boolean {
  if (mediaHasVisual(q.media) || mediaHasVisual(grp.media)) return true;
  if (q.subparts.some((sp) => mediaHasVisual(sp.media))) return true;
  const combined = `${q.stem || ""} ${grp.passage_body || ""}`;
  return /<svg/i.test(combined);
}

export function hasBoundTable(q: Question, grp: QuestionGroup): boolean {
  if (mediaHasTable(q.media) || mediaHasTable(grp.media)) return true;
  if (q.subparts.some((sp) => mediaHasTable(sp.media) || textHasTablePayload(sp.stem || ""))) {
    return true;
  }
  return textHasTablePayload(q.stem || "") || textHasTablePayload(grp.passage_body || "");
}

/**
 * Compute lightweight vs. strong-reasoning task tier purely from PaperSpec constraint density.
 * Never hardcodes model brand rankings — decouples task complexity from volatile model names.
 */
export function computeTaskTier(spec: PaperSpec, summary: PaperSpecSummary): TaskTierInfo {
  const totalQ = summary.totalQuestions ?? 0;
  const secCount = spec.sections.length;
  const hasPassage = spec.sections.some((s) => s.groups.some((g) => g.hasPassage));
  const hasForbidden = Boolean(spec.scope?.forbiddenTopics?.length);
  const normalizedSubject = normalizeAuthoringSubject(spec.subject);
  const isStemHard =
    (normalizedSubject === "math" || normalizedSubject === "science") &&
    (/压轴|综合|模拟|期末|中考|实验探究/.test(`${spec.mode || ""} ${spec.requirement || ""}`) || totalQ >= 16);

  const isStrong =
    totalQ >= 20 ||
    secCount >= 3 ||
    (hasPassage && hasForbidden) ||
    isStemHard ||
    /综合试卷|模拟卷|中考|期末|全卷/.test(`${spec.mode || ""} ${spec.requirement || ""}`);

  if (isStrong) {
    return {
      tier: "strong_reasoning",
      label: "强推理档",
      shortReason:
        totalQ > 0
          ? `本卷含 ${totalQ} 题多约束蓝图${hasForbidden ? "与考纲禁区" : ""}，对模型纪律性要求高`
          : "本卷含多题型/长语篇强约束，对模型推理一致性要求高",
      externalHint:
        "建议切到外部 AI 的「深度思考 / 强推理模式」再粘贴；普通快答模式较易出现漏空、缩水或超纲。",
      apiHint: "不想来回复制或担心免费快答模型翻车？可点击「打开 AI 设置」配置 API，按强推理档一步直出并自动排版。",
      disclaimer:
        "TutorOS Paper 提供地区蓝图规范与排版引擎，试题最终质量取决于所选 AI 模型的推理能力；印发给学生前请老师复核。",
    };
  }

  return {
    tier: "light",
    label: "轻量档",
    shortReason: "题量与约束适中，常规对话模型即可快速生成",
    externalHint: "常规免费 AI 对话模式即可胜任；若发现个别题不够贴合考纲，可在对账页单题微调。",
    apiHint: "也可点击「打开 AI 设置」接入 API 一键直出。",
    disclaimer:
      "TutorOS Paper 提供命题规范与排版引擎，试题内容由所选 AI 生成，印发前请老师快速过目。",
  };
}

export function externalAiAttributionHint(issueCount: number): string {
  if (issueCount <= 0) return "";
  return "检测到外部 AI 本次输出存在漏空、缺题或格式偏差（常见于普通快答模式）。可点击下方「复制该模块重做指令」（多处缺失时可点上方「一键复制全部重做指令」）让 AI 局部补齐，或切换「深度思考模式」重生成；也可直接忽略缺项进入编辑 / 导出。";
}

function countEnglishWords(text: string): number {
  const matches = String(text || "").match(/[A-Za-z]+(?:['’-][A-Za-z]+)*/g);
  return matches ? matches.length : 0;
}

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function matchesCustomKeyword(haystack: string, keyword: string): boolean {
  if (!haystack || !keyword) return false;
  const kw = keyword.trim();
  if (kw.length < 2) return false;
  if (/^[A-Za-z0-9_.\s-]+$/.test(kw)) {
    return new RegExp(`\\b${escapeRegExp(kw)}\\b`, "i").test(haystack);
  }
  return haystack.toLowerCase().includes(kw.toLowerCase());
}

const ENGLISH_LEAK_STOPWORDS = new Set([
  "the", "and", "for", "but", "not", "nor", "yet", "you", "your", "yours",
  "she", "her", "hers", "him", "his", "its", "our", "ours", "they", "them",
  "their", "theirs", "this", "that", "these", "those", "who", "whom", "whose",
  "which", "what", "where", "when", "why", "how", "all", "any", "both", "each",
  "few", "many", "much", "more", "most", "some", "such", "one", "two", "are",
  "was", "were", "been", "being", "have", "has", "had", "does", "did", "can",
  "could", "may", "might", "must", "shall", "should", "will", "would", "with",
  "from", "into", "onto", "upon", "over", "under", "after", "before", "about",
  "above", "below", "between", "among", "through", "during", "without", "within",
  "against", "across", "along", "around", "behind", "beside", "beyond", "near",
  "off", "out", "down", "since", "until", "while", "than", "then", "there",
  "here", "very", "too", "also", "just", "only", "even", "still", "well", "now",
  "because", "although", "though", "unless", "whether", "either", "neither",
  "else", "ever", "per", "via", "myself", "yourself", "himself", "herself",
  "itself", "ourselves", "themselves", "other", "another", "every",
  // Ultra-high-frequency everyday basic words that routinely appear in reading passages
  // without representing a substantive cross-question vocabulary leak.
  "safe", "good", "bad", "new", "old", "big", "small", "long", "short", "high",
  "low", "fast", "slow", "hard", "easy", "free", "full", "open", "close", "hot",
  "cold", "warm", "cool", "day", "time", "way", "year", "work", "home", "life",
  "world", "people", "make", "take", "give", "come", "know", "think", "look",
  "want", "need", "help", "keep", "find", "feel", "live", "love", "like", "use",
  "try", "ask", "tell", "say", "get", "put", "run", "see", "happy", "busy",
  "clean", "clear", "early", "late", "sure", "true", "right", "left", "kind",
  "nice", "fine", "best", "better", "last", "next", "first", "great", "little",
  "young", "water", "food", "school", "friend", "family",
]);

const ESSAY_GIVEN_SCAFFOLD_CLAIM_RE =
  /(?:(?:邮件|书信|短文|文章|日记|演讲稿|发言稿|通知|信件)?(?:开头(?:和结尾|与结尾|及结尾)?|首句|首尾|信头|开头部分))\s*(?:已|已经)?\s*(?:给出|给好|提供|如下|如下所示|写好)/;

const ENGLISH_SCAFFOLD_LINE_RE =
  /(?:^|[\n\r：:。])\s*(?:(?:Dear|Hi|Hello)\s+[A-Z][A-Za-z.\-']*(?:\s+[A-Z][A-Za-z.\-']*)?\s*[,，!！]?|(?:Boys\s+and\s+girls|Ladies\s+and\s+gentlemen|Good\s+(?:morning|afternoon|evening)|My\s+dear\s+friends)\s*[,，!！]?|(?:[A-Z][A-Za-z']*(?:\s+[A-Za-z',\-]+){2,}(?:\s*(?:_{2,}|\.{3,}|…{1,2}|[,，.!?]))?))/m;

export function hasMissingEnglishEssayScaffold(stem: string, passageBody = ""): boolean {
  const combined = `${stem || ""}\n${passageBody || ""}`.trim();
  if (!combined || !ESSAY_GIVEN_SCAFFOLD_CLAIM_RE.test(combined)) return false;
  return !ENGLISH_SCAFFOLD_LINE_RE.test(combined);
}

const CHINESE_LEAK_STOPWORDS = new Set([
  "因为", "所以", "但是", "而且", "如果", "虽然", "或者", "以及", "我们", "你们",
  "他们", "它们", "她们", "这个", "那个", "这些", "那些", "什么", "怎么", "怎样",
  "可以", "应该", "已经", "正在", "一起", "非常", "十分", "比较", "自己", "大家",
  "没有", "不是", "就是", "也是", "都是", "还是", "只是", "并且", "然而", "不过",
  "于是", "因此", "从而", "其中", "之一", "同时", "首先", "其次", "最后", "总之",
]);

const PASSAGE_SOURCE_TYPES = new Set(["reading", "cloze", "task_reading"]);
const VOCAB_LEAK_TARGET_TYPES = new Set(["word_bank", "fill"]);

function normalizeEnglishForms(word: string): string[] {
  const lower = word.toLowerCase();
  const forms = new Set<string>([lower]);
  if (lower.length > 4 && lower.endsWith("ies")) {
    forms.add(`${lower.slice(0, -3)}y`);
  } else if (lower.length > 4 && lower.endsWith("ves")) {
    forms.add(`${lower.slice(0, -3)}f`);
    forms.add(`${lower.slice(0, -3)}fe`);
  } else if (lower.length > 4 && /(?:s|x|z|ch|sh)es$/.test(lower)) {
    forms.add(lower.slice(0, -2));
  } else if (lower.length > 3 && lower.endsWith("s") && !/(?:ss|us|is)$/.test(lower)) {
    forms.add(lower.slice(0, -1));
  }
  return [...forms].filter((f) => f.length >= 3);
}

interface PriorPassageIndex {
  sectionIndex: number;
  label: string;
  rawText: string;
  enForms: Set<string>;
}

function buildPriorPassageIndices(doc: PaperDocument): PriorPassageIndex[] {
  const out: PriorPassageIndex[] = [];
  for (let sIdx = 0; sIdx < doc.sections.length; sIdx++) {
    const sec = doc.sections[sIdx];
    const isReadingLike =
      PASSAGE_SOURCE_TYPES.has(sec.section_type) || /阅读|完形/.test(sec.title);
    if (!isReadingLike) continue;
    const multiGroup = sec.groups.filter((g) => Boolean(g.passage_body?.trim())).length > 1;
    let passageNo = 0;
    for (const grp of sec.groups) {
      const body = (grp.passage_body || "").trim();
      if (!body) continue;
      passageNo += 1;
      const enForms = new Set<string>();
      const enTokens = body.match(/[A-Za-z]{3,}/g) ?? [];
      for (const tok of enTokens) {
        for (const form of normalizeEnglishForms(tok)) {
          enForms.add(form);
        }
      }
      const label = multiGroup ? `「${sec.title}（第 ${passageNo} 篇）」` : `「${sec.title}」`;
      out.push({ sectionIndex: sIdx, label, rawText: body, enForms });
    }
  }
  return out;
}

function isVocabLeakTargetSection(sec: { section_type: string; title: string }): boolean {
  return (
    VOCAB_LEAK_TARGET_TYPES.has(sec.section_type) ||
    /词汇|拼写|选词|字词|默写/.test(sec.title)
  );
}

function extractAnswerLeakCandidates(answers: string[]): Array<{ key: string; display: string; kind: "en" | "zh"; forms: string[] }> {
  const seen = new Set<string>();
  const out: Array<{ key: string; display: string; kind: "en" | "zh"; forms: string[] }> = [];
  for (const rawAns of answers) {
    const pieces = String(rawAns || "")
      .split(/[|｜/／;；,，\n]+/)
      .map((p) => p.trim())
      .filter(Boolean);
    for (const piece of pieces) {
      const enWords = piece.match(/[A-Za-z]{3,}/g) ?? [];
      for (const w of enWords) {
        const forms = normalizeEnglishForms(w);
        if (forms.some((f) => ENGLISH_LEAK_STOPWORDS.has(f))) continue;
        const canonical = forms[forms.length - 1] ?? w.toLowerCase();
        const key = `en:${canonical}`;
        if (seen.has(key)) continue;
        seen.add(key);
        out.push({ key, display: w, kind: "en", forms });
      }
      const cleanedZh = piece.replace(/[^\u4e00-\u9fff]+/g, " ").trim();
      if (cleanedZh) {
        const zhWords = cleanedZh.split(/\s+/).filter((w) => w.length >= 2 && w.length <= 8);
        for (const zw of zhWords) {
          if (CHINESE_LEAK_STOPWORDS.has(zw)) continue;
          const key = `zh:${zw}`;
          if (seen.has(key)) continue;
          seen.add(key);
          out.push({ key, display: zw, kind: "zh", forms: [zw] });
        }
      }
    }
  }
  return out;
}

/**
 * Zero-token deterministic quality advisories (non-blocking).
 * Surfaces practical teacher warnings without ever locking out edit/export.
 */
export function runZeroTokenAdvisories(doc: PaperDocument, spec?: PaperSpec | null): QualityAdvisory[] {
  const advisories: QualityAdvisory[] = [];
  const priorPassages = buildPriorPassageIndices(doc);
  const forbiddenText = (spec?.scope?.forbiddenTopics ?? []).join(" ");
  const forbidPassive = /被动语态/.test(forbiddenText);
  const forbidPresentPerfect = /现在完成时/.test(forbiddenText);
  const customForbidden = (spec?.scope?.customForbiddenTopics ?? [])
    .map((k) => k.trim())
    .filter((k) => k.length >= 2);
  const customHits = new Map<string, { sectionId: string; places: string[] }>();

  let qIndex = 0;
  for (let secIdx = 0; secIdx < doc.sections.length; secIdx++) {
    const sec = doc.sections[secIdx];
    const checkVocabLeak = isVocabLeakTargetSection(sec) && priorPassages.some((p) => p.sectionIndex < secIdx);
    // 1. Choice answer 3-in-a-row streak check within each section
    let streakLetter = "";
    let streakCount = 0;
    let streakStartNo = 0;

    for (const grp of sec.groups) {
      // 2. Passage-level out-of-scope grammar heuristic (English Grade 8 上)
      if (spec?.subject === "english" && grp.passage_body) {
        if (forbidPresentPerfect && /\b(?:have|has)\s+(?:been|done|seen|gone|made|taken|written|read|lived|worked|visited|learned|learnt)\b/i.test(grp.passage_body)) {
          advisories.push({
            id: `adv_pp_${grp.id}`,
            code: "suspected_out_of_scope",
            level: "warning",
            sectionId: sec.id,
            message: `「${sec.title}」材料中疑似出现现在完成时，与当前禁考范围冲突，建议人工复核。`,
          });
        }
        if (forbidPassive && /\b(?:is|are|was|were|be)\s+(?:widely\s+|often\s+|usually\s+)?(?:used|made|built|called|found|given|taken|grown|sold|known|written)\b/i.test(grp.passage_body)) {
          advisories.push({
            id: `adv_passive_${grp.id}`,
            code: "suspected_out_of_scope",
            level: "warning",
            sectionId: sec.id,
            message: `「${sec.title}」材料中疑似出现被动语态，与当前禁考范围冲突，建议人工复核。`,
          });
        }
      }

      if (customForbidden.length > 0 && grp.passage_body) {
        for (const kw of customForbidden) {
          if (matchesCustomKeyword(grp.passage_body, kw)) {
            const entry = customHits.get(kw) ?? { sectionId: sec.id, places: [] };
            const label = `「${sec.title}」材料`;
            if (!entry.places.includes(label)) entry.places.push(label);
            customHits.set(kw, entry);
          }
        }
      }

      for (const q of grp.questions) {
        qIndex += 1;
        const qStemWithSub = [q.stem, ...q.subparts.map((sp) => sp.stem)].filter(Boolean).join("\n");
        if (stemRequiresDiagram(qStemWithSub) && !hasBoundDiagram(q, grp)) {
          advisories.push({
            id: `adv_missing_diagram_${q.id}`,
            code: "missing_diagram",
            level: "warning",
            sectionId: sec.id,
            questionId: q.id,
            questionNo: qIndex,
            message: `第 ${qIndex} 题题干引用了图形（如图/如图所示等）但未附题图，该题未就绪（请补图或改为纯文字）。`,
          });
        }
        if (stemRequiresTable(qStemWithSub) && !hasBoundTable(q, grp)) {
          advisories.push({
            id: `adv_missing_table_${q.id}`,
            code: "missing_table",
            level: "warning",
            sectionId: sec.id,
            questionId: q.id,
            questionNo: qIndex,
            message: `第 ${qIndex} 题题干引用了表格（如下表/按表中条件等）但未附表格数据，该题未就绪（请补表或改写）。`,
          });
        }
        if (q.options.length >= 3 && q.answers.length === 1) {
          const ans = q.answers[0].trim().toUpperCase();
          if (/^[A-D]$/.test(ans)) {
            if (ans === streakLetter) {
              streakCount += 1;
              if (streakCount === 4) {
                advisories.push({
                  id: `adv_streak_${sec.id}_${qIndex}`,
                  code: "choice_streak",
                  level: "info",
                  sectionId: sec.id,
                  message: `「${sec.title}」第 ${streakStartNo}–${qIndex} 题连续 4 题答案为 ${ans}，建议微调选项分布。`,
                });
              }
            } else {
              streakLetter = ans;
              streakCount = 1;
              streakStartNo = qIndex;
            }
          }
        }

        if (spec?.subject === "english" && forbidPassive) {
          const combined = `${q.stem} ${q.options.map((o) => o.text).join(" ")}`;
          if (/\b(?:may|can|will|should|is|are|was|were)\s+be\s+(?:widely\s+|often\s+)?(?:used|made|built|found|given|taken|grown|sold|known|written)\b/i.test(combined)) {
            advisories.push({
              id: `adv_passive_q_${q.id}`,
              code: "suspected_out_of_scope",
              level: "warning",
              sectionId: sec.id,
              message: `第 ${qIndex} 题题干/选项疑似含被动语态，与当前禁考范围冲突，建议改写为主动语态。`,
            });
          }
        }

        if (customForbidden.length > 0) {
          const qText = [
            q.stem,
            ...q.options.map((o) => o.text),
            ...q.subparts.map((sp) => sp.stem),
            ...q.answers,
            q.explanation,
          ]
            .filter(Boolean)
            .join(" ");
          for (const kw of customForbidden) {
            if (matchesCustomKeyword(qText, kw)) {
              const entry = customHits.get(kw) ?? { sectionId: sec.id, places: [] };
              const label = `第 ${qIndex} 题`;
              if (!entry.places.includes(label)) entry.places.push(label);
              customHits.set(kw, entry);
            }
          }
        }

        if (checkVocabLeak && q.answers.length > 0) {
          const candidates = extractAnswerLeakCandidates(q.answers);
          for (const cand of candidates) {
            const matchedLabels: string[] = [];
            for (const passage of priorPassages) {
              if (passage.sectionIndex >= secIdx) continue;
              const hit =
                cand.kind === "en"
                  ? cand.forms.some((f) => passage.enForms.has(f))
                  : passage.rawText.includes(cand.display);
              if (hit && !matchedLabels.includes(passage.label)) {
                matchedLabels.push(passage.label);
              }
            }
            if (matchedLabels.length > 0) {
              const where =
                matchedLabels.length <= 2
                  ? matchedLabels.join("、")
                  : `${matchedLabels.slice(0, 2).join("、")}等 ${matchedLabels.length} 处`;
              advisories.push({
                id: `adv_leak_${sec.id}_${qIndex}_${cand.key}`,
                code: "cross_question_answer_leak",
                level: "warning",
                sectionId: sec.id,
                message: `第 ${qIndex} 题答案词「${cand.display}」在前文${where}材料中已原词出现，疑似跨题泄答，建议替换该题考点或改写前文表述。`,
              });
            }
          }
        }

        if (
          (sec.section_type === "writing" || q.qtype === "writing") &&
          (spec?.subject === "english" ||
            doc.meta?.subject_id === "english" ||
            /英语|英文|笔友|词数\s*\d+|words/i.test(q.stem || ""))
        ) {
          if (hasMissingEnglishEssayScaffold(q.stem || "", grp.passage_body || "")) {
            advisories.push({
              id: `adv_essay_scaffold_${q.id}`,
              code: "essay_scaffold_missing",
              level: "warning",
              sectionId: sec.id,
              questionId: q.id,
              questionNo: qIndex,
              message: `第 ${qIndex} 题作文题干声明「开头/结尾已给出」，但题干中未包含实际英文开头句（脚手架缺失），请补全英文开头句或删去该表述。`,
            });
          }
          if (q.answers.length > 0) {
            const wc = countEnglishWords(q.answers.join(" "));
            if (wc > 0 && wc < 55) {
              advisories.push({
                id: `adv_wc_${q.id}`,
                code: "essay_word_count",
                level: "info",
                sectionId: sec.id,
                message: `书面表达参考范文实测约 ${wc} 词，偏短，建议核对是否符合题干词数要求。`,
              });
            }
          }
        }
      }
    }
  }

  let customIdx = 0;
  for (const [kw, hit] of customHits.entries()) {
    customIdx += 1;
    const where =
      hit.places.length <= 3
        ? hit.places.join("、")
        : `${hit.places.slice(0, 3).join("、")}等 ${hit.places.length} 处`;
    advisories.push({
      id: `adv_custom_forbidden_${customIdx}`,
      code: "suspected_out_of_scope",
      level: "warning",
      sectionId: hit.sectionId,
      message: `${where}疑似命中自定义禁考词「${kw}」，与当前微调范围冲突，建议人工复核。`,
    });
  }

  return advisories;
}
