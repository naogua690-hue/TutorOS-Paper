import { generateEntityId } from "./document.ts";
import { computeNumbering, resolveQuestionScore } from "./numbering.ts";
import type { PaperDocument, CheckIssue } from "./types.ts";
import { SUBJECT_OPTIONS, gradeFromTitle, isBinaryTfOptions, stripLeadingSectionNumeral } from "./constants.ts";
import { defaultQtype, normalizeSectionType } from "./parser.ts";

const headingPattern = /^([^（）()，,。:：]{1,24}?)\s*[（(]?\s*每(?:小)?题\s*(\d+(?:\.\d+)?)\s*分\s*[）)]?$/;
const standaloneScorePattern = /^[（(]?\s*每(?:小)?题\s*(\d+(?:\.\d+)?)\s*分\s*[）)]?[。；;]?$/;

export function importHint(doc: PaperDocument, index: number) {
  const block = doc.unparsed_blocks[index];
  const text = block.raw.trim();
  const source = doc.sources.find(s => s.id === block.span.source_id);
  if (!source || !text || /[\r\n]/.test(text)) return;
  const stripped = stripLeadingSectionNumeral(text);
  const heading = stripped.match(headingPattern);
  const standalone = heading ? null : stripped.match(standaloneScorePattern);
  if (!heading && !standalone) {
    if (!source.raw_source.trimStart().startsWith(text) || block.after_id || text.length > 64 ||
        !/试卷|练习|检测|测试|小测|考试|作业|测验|复习|周测|月考|[卷题]$/.test(text) ||
        /每题|分[）)]?$|^[一二三四五六七八九十]+、/.test(text)) return;
    return { kind: "title" as const, label: "用作卷名", apply() {
      const meta = { ...doc.meta, title: text };
      const grade = gradeFromTitle(text);
      if (!meta.grade && grade) meta.grade = grade;
      if (meta.subject_id === "general")
        meta.subject_id = SUBJECT_OPTIONS.find(o => text.includes(o.label))?.value ?? "general";
      return { ...doc, meta, unparsed_blocks: doc.unparsed_blocks.filter(b => b !== block) };
    }};
  }
  const title = heading ? heading[1].trim() : "";
  const score = Number((heading ?? standalone)![heading ? 2 : 1]);
  if (!Number.isFinite(score) || score <= 0) return;
  const [type, known] = heading ? normalizeSectionType(title, title) : ["general", true] as const;
  if (!known) return;
  // A shared passage is indivisible. Never apply a heading to later sections or another paste.
  const follows = (span?: typeof block.span) => span && span.source_id === block.span.source_id && span.start >= block.span.end;
  const section = doc.sections.find(s => s.groups.some(g => follows(g.questions[0]?.span)));
  if (!section || section.section_type !== "general" || section.score_each != null ||
      section.title !== "普通题组" || !follows(section.groups[0]?.questions[0]?.span)) return;
  if (doc.unparsed_blocks.some(b => b !== block && b.span.source_id === block.span.source_id &&
      /每(?:小)?题|^[一二三四五六七八九十]+、/.test(b.raw.trim()))) return;
  if (standalone) {
    return { kind: "heading" as const, label: "每题设为 " + score + " 分", apply() {
      return {
        ...doc, unparsed_blocks: doc.unparsed_blocks.filter(b => b !== block),
        sections: doc.sections.map(s => s !== section ? s : { ...s, score_each: score }),
      };
    }};
  }
  return { kind: "heading" as const, label: "设为" + title + "，每题 " + score + " 分", apply() {
    return {
      ...doc, unparsed_blocks: doc.unparsed_blocks.filter(b => b !== block),
      sections: doc.sections.map(s => s !== section ? s : {
        ...s, title, section_type: type, score_each: score,
        groups: s.groups.map(g => ({ ...g, questions: g.questions.map(q => ({
          ...q, qtype: defaultQtype(type, q.options.length > 0),
        })) })),
      }),
    };
  }};
}

export function removeBlockIssue(issues: CheckIssue[], index: number, before: PaperDocument, after: PaperDocument) {
  const resolved = issues.filter(issue => issue.code === "unparsed_block")[index];
  const scored = new Set<string>();
  for (const [i, section] of after.sections.entries()) {
    if (!section.score_each || section.score_each === before.sections[i]?.score_each) continue;
    scored.add(section.id);
    for (const group of section.groups) for (const q of group.questions) {
      if (resolveQuestionScore(q, section) > 0) scored.add(q.id);
    }
  }
  let blockIndex = 0;
  return issues.filter(issue => {
    if (issue === resolved) return false;
    // The backend shares score_check between missing marks and conflicting subpart totals.
    const missing = issue.code === "missing_score" ||
      (issue.code === "score_check" && issue.message.includes("缺少分值"));
    return !(missing && issue.level === "warning" && scored.has(issue.entity_id));
  }).map(issue => {
    if (issue.code !== "unparsed_block") return issue;
    const id = "unparsed_" + blockIndex++;
    return /^unparsed_\d+$/.test(issue.entity_id) ? { ...issue, entity_id: id } : issue;
  });
}

export interface AppendPaperOptions {
  mergeMatchingSections?: boolean;
  /** Optional cap on number of incoming questions to keep after dedup (for + AI 补题). */
  maxCount?: number;
}

export const NEAR_DUP_THRESHOLD = 0.65;

/** Character bigram Dice similarity (0..1) on already-normalized strings. */
export function stemSimilarity(a: string, b: string): number {
  if (!a || !b) return 0;
  if (a === b) return 1;
  if (a.length < 2 || b.length < 2) return 0;
  const bgA = new Map<string, number>();
  for (let i = 0; i < a.length - 1; i++) {
    const g = a.slice(i, i + 2);
    bgA.set(g, (bgA.get(g) ?? 0) + 1);
  }
  const bgB = new Map<string, number>();
  for (let i = 0; i < b.length - 1; i++) {
    const g = b.slice(i, i + 2);
    bgB.set(g, (bgB.get(g) ?? 0) + 1);
  }
  let overlap = 0;
  for (const [g, countA] of bgA.entries()) {
    const countB = bgB.get(g);
    if (countB) overlap += Math.min(countA, countB);
  }
  const total = (a.length - 1) + (b.length - 1);
  return total > 0 ? (2 * overlap) / total : 0;
}

const NUMBERED_PART_SECTION_RE = /[（(][一二三四五六七八九十\d]+[）)]\s*$|第[一二三四五六七八九十\d]+部分/;
const SYNONYM_SECTION_TITLES: Record<string, Record<string, string>> = {
  choice: {
    选择: "选择题",
    选择题: "选择题",
    单选: "选择题",
    单选题: "选择题",
    单项选择: "选择题",
    单项选择题: "选择题",
  },
  fill: {
    填空: "填空题",
    填空题: "填空题",
  },
};

const LEADING_QUESTION_NO_RE = /^\s*(?:第\s*\d+\s*题[：:、.．\s]*|\d+\s*[.．、)）]\s*)/;
const TRAILING_EMPTY_PARENS_RE = /(?:[\s\u3000]*[（(][\s\u3000]*[）)])+[\s\u3000]*$/;
const STEM_DEDUP_STRIP_RE = /[\s\u3000$＄，,。．.；;：:、！？!?'"“”‘’（）()［］\[\]【】《》〈〉「」『』{}…·_＿]+/g;

export function normalizeStemForDedup(stem: string): string {
  return String(stem || "")
    .replace(LEADING_QUESTION_NO_RE, "")
    .replace(TRAILING_EMPTY_PARENS_RE, "")
    .replace(STEM_DEDUP_STRIP_RE, "")
    .toLowerCase();
}

function questionDedupKey(
  q: PaperDocument["sections"][number]["groups"][number]["questions"][number]
): string {
  const normStem = normalizeStemForDedup(q.stem || "");
  if (!normStem || normStem.length < 4 || /^\d+$/.test(normStem)) return "";
  if (q.options && q.options.length > 0 && !isBinaryTfOptions(q.options)) {
    const normOpts = q.options
      .map((o) => normalizeStemForDedup(o.text || ""))
      .filter(Boolean)
      .sort()
      .join("|");
    return normOpts ? `${normStem}||${normOpts}` : normStem;
  }
  return normStem;
}

function hasSharedPassage(sec: PaperDocument["sections"][number]): boolean {
  return sec.groups.some(
    (g) =>
      Boolean(g.passage_body?.trim()) ||
      Boolean(g.word_bank && g.word_bank.length > 0) ||
      Boolean(g.task_options && g.task_options.length > 0)
  );
}

export function appendPaper(
  base: PaperDocument,
  incoming: PaperDocument,
  checks: CheckIssue[],
  options: AppendPaperOptions = {},
  existingChecks: CheckIssue[] = []
) {
  const mergeMatchingSections = options.mergeMatchingSections ?? true;
  const part = structuredClone(incoming);
  const ids = new Map<string, string>();
  function rename(item: { id: string }, prefix: string) {
    const id = generateEntityId(prefix);
    ids.set(item.id, id);
    item.id = id;
  }
  for (const s of part.sources) rename(s, "src");
  for (const s of part.sections) {
    rename(s, "sec");
    for (const g of s.groups) {
      rename(g, "grp");
      for (const q of g.questions) {
        rename(q, "q");
        if (q.span) q.span.source_id = ids.get(q.span.source_id) ?? q.span.source_id;
        for (const sub of q.subparts) rename(sub, "part");
      }
    }
  }
  for (const [i, b] of part.unparsed_blocks.entries()) {
    ids.set("unparsed_" + i, "unparsed_" + (base.unparsed_blocks.length + i));
    b.span.source_id = ids.get(b.span.source_id) ?? b.span.source_id;
    if (b.after_id) b.after_id = ids.get(b.after_id) ?? null;
  }

  const mergedSections = base.sections.map((s) => structuredClone(s));
  const sectionKey = (s: PaperDocument["sections"][number]) => {
    const normTitle = stripLeadingSectionNumeral(s.title);
    if (!normTitle || (normTitle === "普通题组" && s.section_type === "general")) return "";
    return `${s.section_type}::${normTitle}`;
  };
  const basicSectionKey = (s: PaperDocument["sections"][number]) => {
    if (hasSharedPassage(s)) return "";
    const normTitle = stripLeadingSectionNumeral(s.title);
    if (!normTitle || NUMBERED_PART_SECTION_RE.test(normTitle)) return "";
    if (s.section_type === "true_false") return "syn::true_false";
    const synMap = SYNONYM_SECTION_TITLES[s.section_type];
    const canonical = synMap?.[normTitle];
    if (canonical) return `syn::${s.section_type}::${canonical}`;
    return "";
  };
  const baseByKey = new Map<string, number>();
  const baseByBasicKey = new Map<string, number>();
  mergedSections.forEach((s, idx) => {
    const key = sectionKey(s);
    if (key && !baseByKey.has(key)) baseByKey.set(key, idx);
    const bKey = basicSectionKey(s);
    if (bKey && !baseByBasicKey.has(bKey)) baseByBasicKey.set(bKey, idx);
  });

  const seenDedupKeys = new Set<string>();
  const seenDedupSigs: string[] = [];
  for (const s of mergedSections) {
    for (const g of s.groups) {
      for (const q of g.questions) {
        const dKey = questionDedupKey(q);
        if (dKey) {
          seenDedupKeys.add(dKey);
          seenDedupSigs.push(dKey);
        }
      }
    }
  }

  let dedupedCount = 0;
  let nearDedupedCount = 0;
  let truncatedCount = 0;
  const maxCount =
    typeof options.maxCount === "number" && Number.isFinite(options.maxCount) && options.maxCount > 0
      ? Math.floor(options.maxCount)
      : undefined;
  let keptTotal = 0;
  const droppedIds = new Set<string>();
  const keptIncomingSections: PaperDocument["sections"] = [];
  for (const sec of part.sections) {
    const keptGroups: typeof sec.groups = [];
    for (const g of sec.groups) {
      const keptQuestions: typeof g.questions = [];
      for (const q of g.questions) {
        const dKey = questionDedupKey(q);
        const normStem = normalizeStemForDedup(q.stem || "");
        let isNearDup = false;
        if (dKey && !seenDedupKeys.has(dKey) && normStem.length >= 6) {
          for (const prev of seenDedupSigs) {
            if (Math.abs(dKey.length - prev.length) > Math.max(dKey.length, prev.length) * 0.55) continue;
            if (stemSimilarity(dKey, prev) >= NEAR_DUP_THRESHOLD) {
              isNearDup = true;
              break;
            }
          }
        }
        if (dKey && (seenDedupKeys.has(dKey) || isNearDup)) {
          dedupedCount += 1;
          if (isNearDup) nearDedupedCount += 1;
          droppedIds.add(q.id);
          for (const sub of q.subparts) droppedIds.add(sub.id);
          continue;
        }
        if (maxCount !== undefined && keptTotal >= maxCount) {
          truncatedCount += 1;
          droppedIds.add(q.id);
          for (const sub of q.subparts) droppedIds.add(sub.id);
          continue;
        }
        if (dKey) {
          seenDedupKeys.add(dKey);
          seenDedupSigs.push(dKey);
        }
        keptTotal += 1;
        keptQuestions.push(q);
      }
      if (keptQuestions.length > 0) {
        g.questions = keptQuestions;
        keptGroups.push(g);
      } else {
        droppedIds.add(g.id);
      }
    }
    if (keptGroups.length > 0) {
      sec.groups = keptGroups;
      keptIncomingSections.push(sec);
    } else {
      droppedIds.add(sec.id);
    }
  }

  const mergedSectionIds: string[] = [];
  for (const sec of keptIncomingSections) {
    const key = mergeMatchingSections ? sectionKey(sec) : "";
    const bKey = mergeMatchingSections ? basicSectionKey(sec) : "";
    const targetIdx =
      (key ? baseByKey.get(key) : undefined) ??
      (bKey ? baseByBasicKey.get(bKey) : undefined);
    if (targetIdx !== undefined) {
      const target = mergedSections[targetIdx];
      // Preserve explicit question score when merging into a section with a different score_each.
      for (const g of sec.groups) {
        for (const q of g.questions) {
          if (q.points_value == null && sec.score_each != null && sec.score_each !== target.score_each) {
            q.points_value = sec.score_each;
          }
        }
      }
      target.groups.push(...sec.groups);
      mergedSectionIds.push(target.id);
      ids.set(sec.id, target.id);
    } else {
      mergedSections.push(sec);
      const newIdx = mergedSections.length - 1;
      if (key && !baseByKey.has(key)) baseByKey.set(key, newIdx);
      if (bKey && !baseByBasicKey.has(bKey)) baseByBasicKey.set(bKey, newIdx);
    }
  }

  const mergedDoc: PaperDocument = {
    ...base,
    sources: base.sources.concat(part.sources),
    sections: mergedSections,
    unparsed_blocks: base.unparsed_blocks.concat(part.unparsed_blocks),
  };

  const finalNumbering = computeNumbering(mergedDoc);
  const remapIssueList = (list: CheckIssue[], mapIds: boolean) =>
    list
      .filter((issue) => {
        if (!mapIds) return true;
        const mappedEntity = ids.get(issue.entity_id) ?? issue.entity_id;
        return !droppedIds.has(mappedEntity);
      })
      .map((issue) => {
        const entityId = mapIds ? (ids.get(issue.entity_id) ?? issue.entity_id) : issue.entity_id;
        const groupId = issue.group_id
          ? mapIds
            ? (ids.get(issue.group_id) ?? issue.group_id)
            : issue.group_id
          : undefined;
        const mappedNo = finalNumbering.questionNoById[entityId];
        const n = mappedNo ?? issue.question_no;
        return {
          ...issue,
          entity_id: entityId,
          group_id: groupId,
          question_no: n,
          message: n != null && mappedNo != null
            ? issue.message.replace(/^第\s*\d+\s*题/, "第 " + n + " 题")
            : issue.message,
        };
      });

  const appendedIssues = remapIssueList(checks, true);
  const remappedExisting = remapIssueList(existingChecks, false);
  const notes: string[] = [];
  if (dedupedCount > 0) {
    notes.push(
      nearDedupedCount > 0
        ? `已过滤 ${dedupedCount} 道重复/近义雷同题（含 ${nearDedupedCount} 道近义题）`
        : `已过滤 ${dedupedCount} 道重复题`
    );
  }
  if (truncatedCount > 0) {
    notes.push(`超出目标题量，已截断 ${truncatedCount} 题`);
  }
  return {
    issues: appendedIssues,
    existingIssues: remappedExisting,
    mergedCount: mergedSectionIds.length,
    dedupedCount,
    nearDedupedCount,
    truncatedCount,
    dedupNote: notes.join("，"),
    doc: mergedDoc,
  };
}

export interface ReviewIssueItem {
  key: string;
  level: CheckIssue["level"];
  message: string;
  targetId: string | null;
  targetLabel: string;
}

const REVIEW_CODE_LABELS: Record<string, string> = {
  missing_answer: "缺少参考答案",
  missing_score: "缺少分值设置",
  empty_stem: "题干内容为空",
  empty_options: "选项内容为空",
  score_check: "分值需要核对",
};

function sanitizeReviewMessage(raw: string, code: string): string {
  const cleaned = String(raw || "")
    .replace(/\b(missing_answer|missing_score|empty_stem|empty_options|score_check|unparsed_block)\b/gi, "")
    .replace(/^[\s:：·\-—]+/, "")
    .trim();
  return cleaned || REVIEW_CODE_LABELS[code] || "请核对题目内容";
}

export function describeReviewIssues(doc: PaperDocument, issues: CheckIssue[]): ReviewIssueItem[] {
  const numbering = computeNumbering(doc);
  const sectionLabels = new Map(numbering.sections.map((s) => [s.sectionId, s.displayHeading]));
  const groupIds = new Set<string>();
  const groupSectionLabel = new Map<string, string>();
  for (const [sIdx, sec] of doc.sections.entries()) {
    const heading = numbering.sections[sIdx]?.displayHeading || sec.title || "大题";
    for (const grp of sec.groups) {
      groupIds.add(grp.id);
      groupSectionLabel.set(grp.id, heading);
    }
  }

  return issues
    .filter((issue) => issue.code !== "unparsed_block")
    .map((issue, idx) => {
      const entityId = issue.entity_id || "";
      const fallbackGroupId = issue.group_id || "";
      let targetId: string | null = null;
      let targetLabel = "";

      if (entityId && entityId in numbering.questionNoById) {
        targetId = entityId;
        targetLabel = `第 ${numbering.questionNoById[entityId]} 题`;
      } else if (entityId && sectionLabels.has(entityId)) {
        targetId = entityId;
        targetLabel = sectionLabels.get(entityId) || "大题";
      } else if (entityId && groupIds.has(entityId)) {
        targetId = entityId;
        targetLabel = `${groupSectionLabel.get(entityId) || "大题"} · 题组`;
      } else if (fallbackGroupId && groupIds.has(fallbackGroupId)) {
        targetId = fallbackGroupId;
        targetLabel = `${groupSectionLabel.get(fallbackGroupId) || "大题"} · 题组`;
      }

      return {
        key: `${issue.level}-${entityId || fallbackGroupId || "item"}-${idx}`,
        level: issue.level,
        message: sanitizeReviewMessage(issue.message, issue.code),
        targetId,
        targetLabel,
      };
    });
}

