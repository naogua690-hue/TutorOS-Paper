import { summarizePaperSpec } from "./compileSpec.ts";
import { externalAiAttributionHint, runZeroTokenAdvisories } from "./tier.ts";
import type { PaperDocument, PaperSection } from "../types.ts";
import type {
  PaperSpec,
  ReconcileIssue,
  ReconcileResult,
  RepairScope,
} from "./types.ts";

const PASSAGE_BLANK_TYPES = new Set(["cloze", "grammar", "word_bank"]);

function countPassageBlanks(passage: string): number {
  if (!passage) return 0;
  const numbered = passage.match(/\(\s*\d+\s*\)\s*_{2,}|\d+\s*_{2,}/g);
  if (numbered && numbered.length > 0) return numbered.length;
  const plain = passage.match(/_{3,}/g);
  return plain ? plain.length : 0;
}

function sectionQuestionCount(sec: PaperSection): number {
  return sec.groups.reduce((sum, g) => sum + g.questions.length, 0);
}

function sectionTotalPoints(sec: PaperSection): number {
  let total = 0;
  for (const grp of sec.groups) {
    for (const q of grp.questions) {
      const pts =
        typeof q.points_value === "number"
          ? q.points_value
          : typeof sec.score_each === "number"
            ? sec.score_each
            : 0;
      total += pts;
    }
  }
  return Math.round(total * 100) / 100;
}

function recommendedScopeForType(secType: string): RepairScope {
  if (PASSAGE_BLANK_TYPES.has(secType) || secType === "reading" || secType === "task_reading") {
    return "group";
  }
  return "section";
}

const LEADING_QNO_RE = /^\s*(\d{1,3})\s*[.．、)）]/;

interface ObservedQuestionNumber {
  num: number;
  sectionId: string;
  sectionTitle: string;
}

function extractObservedQuestionNumbers(
  doc: PaperDocument,
  overrideNumbers?: number[],
): ObservedQuestionNumber[] {
  const flatRefs: Array<{ sectionId: string; sectionTitle: string; span?: { source_id: string; start: number; end: number }; stem: string }> = [];
  for (const sec of doc.sections) {
    for (const grp of sec.groups) {
      for (const q of grp.questions) {
        flatRefs.push({ sectionId: sec.id, sectionTitle: sec.title, span: q.span, stem: q.stem });
      }
    }
  }
  if (overrideNumbers && overrideNumbers.length > 0) {
    return overrideNumbers
      .filter((n) => Number.isInteger(n) && n > 0)
      .map((num, idx) => ({
        num,
        sectionId: flatRefs[idx]?.sectionId ?? doc.sections[0]?.id ?? "",
        sectionTitle: flatRefs[idx]?.sectionTitle ?? doc.sections[0]?.title ?? "",
      }));
  }
  const sourceById = new Map<string, string>();
  for (const src of doc.sources ?? []) {
    if (src.id && typeof src.raw_source === "string") {
      sourceById.set(src.id, src.raw_source);
    }
  }
  const out: ObservedQuestionNumber[] = [];
  for (const ref of flatRefs) {
    let found: number | null = null;
    if (ref.span) {
      const raw = sourceById.get(ref.span.source_id);
      if (raw && ref.span.start >= 0 && ref.span.start < raw.length) {
        const snippet = raw.slice(ref.span.start, Math.min(raw.length, ref.span.start + 32));
        const m = LEADING_QNO_RE.exec(snippet);
        if (m) found = Number.parseInt(m[1], 10);
      }
    }
    if (found === null) {
      const mStem = LEADING_QNO_RE.exec(ref.stem || "");
      if (mStem) found = Number.parseInt(mStem[1], 10);
    }
    if (found !== null && Number.isFinite(found) && found > 0) {
      out.push({ num: found, sectionId: ref.sectionId, sectionTitle: ref.sectionTitle });
    }
  }
  return out;
}

function detectNumberingAnomalyIssue(
  doc: PaperDocument,
  overrideNumbers?: number[],
): ReconcileIssue | null {
  const observed = extractObservedQuestionNumbers(doc, overrideNumbers);
  if (observed.length < 2) return null;
  const anomalies: string[] = [];
  let firstSectionId = "";
  let firstSectionTitle = "";
  for (let i = 1; i < observed.length; i++) {
    const prev = observed[i - 1];
    const curr = observed[i];
    if (curr.num <= prev.num) {
      anomalies.push(`${prev.num} → ${curr.num}（题号倒退/重置）`);
      if (!firstSectionId) {
        firstSectionId = curr.sectionId;
        firstSectionTitle = curr.sectionTitle;
      }
    } else if (curr.num - prev.num >= 3) {
      anomalies.push(`${prev.num} → ${curr.num}（跳号 ${curr.num - prev.num - 1} 题）`);
      if (!firstSectionId) {
        firstSectionId = curr.sectionId;
        firstSectionTitle = curr.sectionTitle;
      }
    }
  }
  if (anomalies.length === 0) return null;
  const preview =
    anomalies.length <= 3
      ? anomalies.join("、")
      : `${anomalies.slice(0, 3).join("、")}等 ${anomalies.length} 处`;
  return {
    id: `numbering_anomaly_${firstSectionId || "paper"}`,
    kind: "numbering_anomaly",
    ...(firstSectionId ? { sectionId: firstSectionId } : {}),
    ...(firstSectionTitle ? { sectionTitle: firstSectionTitle } : {}),
    recommendedScope: "section",
    message: `检测到题号异常（${preview}），疑似外部 AI 重置题号或大跨度跳号。请点击「查看或修改原文」修正题号，或重做异常大题。`,
  };
}

/**
 * Reconcile a parsed PaperDocument against a locked PaperSpec.
 * Four explicit states:
 * - free_edit:        no locked spec sections
 * - complete:         100% of locked counts, scores, and passage blanks match
 * - incomplete_draft: confirmed structural shortage, score mismatch, blank mismatch, or format issue
 * - needs_review:     ambiguous / unresolved teacher notes needing human verification
 */
export function reconcileDocument(
  doc: PaperDocument,
  spec?: PaperSpec | null,
  options?: { originalNumbers?: number[] },
): ReconcileResult {
  const actualQuestions = doc.sections.reduce((s, sec) => s + sectionQuestionCount(sec), 0);
  const actualPoints =
    Math.round(doc.sections.reduce((s, sec) => s + sectionTotalPoints(sec), 0) * 100) / 100;
  const numberingIssue = detectNumberingAnomalyIssue(doc, options?.originalNumbers);

  if (!spec || spec.sections.length === 0) {
    const freeIssues = numberingIssue ? [numberingIssue] : [];
    return {
      status: "free_edit",
      specId: spec?.id,
      specRevision: spec?.revision,
      expectedQuestions: null,
      actualQuestions,
      expectedPoints: null,
      actualPoints,
      issues: freeIssues,
      advisories: runZeroTokenAdvisories(doc, spec),
    };
  }

  const summary = summarizePaperSpec(spec);
  const issues: ReconcileIssue[] = [];
  const usedDocSectionIndices = new Set<number>();

  for (let i = 0; i < spec.sections.length; i++) {
    const specSec = spec.sections[i];
    const secSum = summary.sections[i];

    // Match by section_type first (in order, not yet consumed)
    let matchedIdx = doc.sections.findIndex(
      (ds, idx) => !usedDocSectionIndices.has(idx) && ds.section_type === specSec.type,
    );
    // Secondary fallback: match by title inclusion
    if (matchedIdx < 0 && secSum.title) {
      matchedIdx = doc.sections.findIndex(
        (ds, idx) =>
          !usedDocSectionIndices.has(idx) &&
          (ds.title.includes(secSum.title) || secSum.title.includes(ds.title)),
      );
    }

    if (matchedIdx < 0) {
      issues.push({
        id: `missing_sec_${specSec.id}`,
        kind: "structural_shortage",
        sectionId: specSec.id,
        sectionTitle: secSum.title,
        expectedCount: secSum.count ?? undefined,
        actualCount: 0,
        expectedPoints: secSum.points ?? undefined,
        actualPoints: 0,
        recommendedScope: "section",
        message: `缺少「${secSum.title}」大题（预计 ${secSum.count ?? "?"} 题，${secSum.points ?? "?"} 分）。`,
      });
      continue;
    }

    usedDocSectionIndices.add(matchedIdx);
    const docSec = doc.sections[matchedIdx];
    const docQCount = sectionQuestionCount(docSec);
    const docPts = sectionTotalPoints(docSec);

    // Scenario A: unnumbered writing section (writing exists, 0 questions, but unparsed text has writing fields)
    if (specSec.type === "writing" && docQCount === 0) {
      const hasWritingUnparsed = (doc.unparsed_blocks ?? []).some(
        (b) =>
          b.after_id === docSec.id ||
          /评分|答案|解析/.test(b.raw),
      );
      if (hasWritingUnparsed || docSec.student_direction.trim().length > 15) {
        issues.push({
          id: `unnumbered_writing_${specSec.id}`,
          kind: "format_fixable",
          sectionId: specSec.id,
          sectionTitle: secSum.title,
          expectedCount: secSum.count ?? 1,
          actualCount: 0,
          expectedPoints: secSum.points ?? undefined,
          actualPoints: 0,
          canLocalFix: true,
          message: `检测到「${secSum.title}」（${secSum.points ?? 20} 分）已存在但缺少题号，暂未计入已识别分值，可直接点「一键本地整理」补齐，无需重新请求 AI。`,
        });
        continue;
      }
    }

    // Count comparison
    if (secSum.count !== null && docQCount < secSum.count) {
      const missingPts =
        secSum.points !== null ? Math.round((secSum.points - docPts) * 100) / 100 : undefined;
      issues.push({
        id: `shortage_${specSec.id}`,
        kind: "structural_shortage",
        sectionId: specSec.id,
        sectionTitle: secSum.title,
        expectedCount: secSum.count,
        actualCount: docQCount,
        expectedPoints: secSum.points ?? undefined,
        actualPoints: docPts,
        recommendedScope: recommendedScopeForType(specSec.type),
        message: `「${secSum.title}」题量不足：预计 ${secSum.count} 题，实际 ${docQCount} 题${missingPts && missingPts > 0 ? `，缺少 ${missingPts} 分` : ""}。`,
      });
    } else if (secSum.count !== null && docQCount > secSum.count) {
      if (specSec.type === "writing" && secSum.count === 1 && docQCount > 1) {
        issues.push({
          id: `writing_split_${specSec.id}`,
          kind: "writing_split_error",
          sectionId: specSec.id,
          sectionTitle: secSum.title,
          expectedCount: 1,
          actualCount: docQCount,
          expectedPoints: secSum.points ?? undefined,
          actualPoints: docPts,
          recommendedScope: "section",
          message: `「${secSum.title}」蓝图目标为 1 道写作题，但实际被拆成了 ${docQCount} 道编号题（疑似 AI 将写作要点/提纲误写成多道连续编号题）。请点击「查看或修改原文」合并为单题，或点击「复制该模块重做指令」重新生成。`,
        });
      } else {
        issues.push({
          id: `overflow_${specSec.id}`,
          kind: "structural_overflow",
          sectionId: specSec.id,
          sectionTitle: secSum.title,
          expectedCount: secSum.count,
          actualCount: docQCount,
          recommendedScope: "section",
          message: `「${secSum.title}」题量超出：预计 ${secSum.count} 题，实际 ${docQCount} 题。`,
        });
      }
    }

    // Score comparison (only if counts matched or score differs noticeably)
    if (
      secSum.points !== null &&
      docQCount === secSum.count &&
      Math.abs(docPts - secSum.points) > 0.01
    ) {
      issues.push({
        id: `score_${specSec.id}`,
        kind: "score_mismatch",
        sectionId: specSec.id,
        sectionTitle: secSum.title,
        expectedPoints: secSum.points,
        actualPoints: docPts,
        canLocalFix: true,
        message: `「${secSum.title}」分值不一致：预计 ${secSum.points} 分，实际 ${docPts} 分。`,
      });
    }

    // Passage blank count check for cloze / grammar / word_bank
    if (PASSAGE_BLANK_TYPES.has(specSec.type)) {
      for (const grp of docSec.groups) {
        if (grp.passage_body && grp.questions.length > 0) {
          const blanks = countPassageBlanks(grp.passage_body);
          if (blanks > 0 && blanks !== grp.questions.length) {
            issues.push({
              id: `blanks_${specSec.id}_${grp.id}`,
              kind: "passage_blank_mismatch",
              sectionId: specSec.id,
              groupId: grp.id,
              sectionTitle: secSum.title,
              expectedCount: grp.questions.length,
              actualCount: blanks,
              recommendedScope: "group",
              message: `「${secSum.title}」短文空位数（${blanks}）与小题数（${grp.questions.length}）不一致，建议整组重做。`,
            });
          }
        }
      }
    }
  }

  if (numberingIssue) {
    issues.push(numberingIssue);
  }

  // Flag unresolved free-text teacher requirements for human check
  if (spec.unresolvedNotes?.length) {
    for (let idx = 0; idx < spec.unresolvedNotes.length; idx++) {
      issues.push({
        id: `unresolved_${idx}`,
        kind: "needs_teacher_check",
        message: spec.unresolvedNotes[idx],
      });
    }
  }

  const hasHardFailure = issues.some(
    (iss) =>
      iss.kind === "structural_shortage" ||
      iss.kind === "structural_overflow" ||
      iss.kind === "score_mismatch" ||
      iss.kind === "passage_blank_mismatch" ||
      iss.kind === "numbering_anomaly" ||
      iss.kind === "writing_split_error" ||
      iss.kind === "format_fixable",
  );
  const hasReviewNote = issues.some((iss) => iss.kind === "needs_teacher_check");

  const status = hasHardFailure
    ? "incomplete_draft"
    : hasReviewNote
      ? "needs_review"
      : "complete";

  const advisories = runZeroTokenAdvisories(doc, spec);
  return {
    status,
    specId: spec.id,
    specRevision: spec.revision,
    expectedQuestions: summary.totalQuestions,
    actualQuestions,
    expectedPoints: summary.totalPoints,
    actualPoints,
    issues,
    advisories,
    ...(hasHardFailure ? { attributionHint: externalAiAttributionHint(issues.length) } : {}),
  };
}
