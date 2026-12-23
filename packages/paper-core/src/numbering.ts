/**
 * Global sequential question numbering, score rollups, and passage blank resolution.
 * Matches backend/to_material.py and backend/render_word.py semantics.
 */

import {
  formatSectionHeading,
  getChineseSectionNumeral,
  stripLeadingSectionNumeral,
} from "./constants.ts";
import type {
  NumberedQuestionRef,
  NumberingSummary,
  PaperDocument,
  PaperSection,
  Question,
  SectionSummary,
} from "./types.ts";

function roundScore(value: number): number {
  return Math.round((value + Number.EPSILON) * 1000) / 1000;
}

export function resolveQuestionScore(question: Question, section: PaperSection): number {
  if (typeof question.points_value === "number" && Number.isFinite(question.points_value)) {
    return roundScore(question.points_value);
  }
  if (question.subparts && question.subparts.length > 0) {
    const hasSubScores = question.subparts.some(
      (p) => typeof p.points_value === "number" && Number.isFinite(p.points_value)
    );
    if (hasSubScores) {
      const sum = question.subparts.reduce(
        (acc, p) => acc + (typeof p.points_value === "number" ? p.points_value : 0),
        0
      );
      return roundScore(sum);
    }
  }
  if (typeof section.score_each === "number" && Number.isFinite(section.score_each)) {
    return roundScore(section.score_each);
  }
  return 0;
}

export function computeNumbering(doc: PaperDocument): NumberingSummary {
  const questionNoById: Record<string, number> = {};
  const questions: NumberedQuestionRef[] = [];
  const sections: SectionSummary[] = [];
  let globalNo = 0;
  let totalScore = 0;

  for (let sIdx = 0; sIdx < doc.sections.length; sIdx++) {
    const sec = doc.sections[sIdx];
    let secCount = 0;
    let secScore = 0;
    let firstNo: number | null = null;
    let lastNo: number | null = null;

    for (let gIdx = 0; gIdx < sec.groups.length; gIdx++) {
      const grp = sec.groups[gIdx];
      for (let qIdx = 0; qIdx < grp.questions.length; qIdx++) {
        const q = grp.questions[qIdx];
        globalNo += 1;
        secCount += 1;
        if (firstNo === null) firstNo = globalNo;
        lastNo = globalNo;

        const score = resolveQuestionScore(q, sec);
        secScore = roundScore(secScore + score);
        totalScore = roundScore(totalScore + score);
        questionNoById[q.id] = globalNo;

        questions.push({
          globalNo,
          sectionIndex: sIdx,
          groupIndex: gIdx,
          questionIndex: qIdx,
          sectionId: sec.id,
          groupId: grp.id,
          questionId: q.id,
          score,
          sectionTitle: sec.title,
          sectionType: sec.section_type,
          question: q,
        });
      }
    }

    sections.push({
      sectionId: sec.id,
      sectionIndex: sIdx,
      displayNumeral: getChineseSectionNumeral(sIdx),
      cleanTitle: stripLeadingSectionNumeral(sec.title) || `大题 ${sIdx + 1}`,
      displayHeading: formatSectionHeading(sIdx, sec.title),
      questionCount: secCount,
      totalScore: secScore,
      firstQuestionNo: firstNo,
      lastQuestionNo: lastNo,
    });
  }

  return {
    questionCount: globalNo,
    totalScore,
    questionNoById,
    questions,
    sections,
  };
}

const PASSAGE_BLANK_RE = /(?:[（(](\d+)[)）]\s*_{2,}|_{2,}(\d+)_{2,}|\[\[(\d+)\]\])/g;

/**
 * Resolve passage blanks for cloze / grammar / word_bank / translation.
 * Preserves already-global numbering (e.g. (5)____, (6)____ when first=5)
 * and shifts 1-based numbering ((1)____, (2)____ -> (5), (6)).
 */
export function resolvePassageBlanks(
  body: string,
  sectionType: string,
  firstQuestionNo: number,
  questionCount: number
): string {
  if (!body || !["cloze", "grammar", "word_bank", "translation"].includes(sectionType)) {
    return body;
  }

  const matchedNums: number[] = [];
  for (const m of body.matchAll(PASSAGE_BLANK_RE)) {
    const raw = m[1] || m[2] || m[3];
    if (raw) matchedNums.push(Number.parseInt(raw, 10));
  }

  const alreadyGlobal =
    matchedNums.length > 0 &&
    firstQuestionNo > 1 &&
    Math.min(...matchedNums) >= firstQuestionNo &&
    (questionCount <= 0 || Math.max(...matchedNums) < firstQuestionNo + questionCount);

  return body.replace(PASSAGE_BLANK_RE, (_full, g1, g2, g3) => {
    const rawN = Number.parseInt(g1 || g2 || g3, 10);
    const n = alreadyGlobal ? rawN : firstQuestionNo + rawN - 1;
    return sectionType === "cloze" ? `___${n}___` : `(${n}) __________`;
  });
}
