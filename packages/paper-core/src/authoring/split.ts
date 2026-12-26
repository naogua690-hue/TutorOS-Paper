import type { BatchChunkPlan, PaperSpec, PaperSpecSummary } from "./types.ts";

/**
 * Software-controlled deterministic batch planner for large papers (e.g. 100-pt exams).
 * Never lets external AI decide where to stop or split; never cuts a section in half.
 */
export function planBatches(
  spec: PaperSpec,
  summary: PaperSpecSummary,
  maxQuestionsPerBatch = 25,
): BatchChunkPlan[] {
  if (!spec.sections.length || !summary.isCompleteSpec) {
    return [];
  }

  const totalQ = summary.totalQuestions ?? 0;
  if (totalQ <= maxQuestionsPerBatch) {
    return [
      {
        batchIndex: 1,
        totalBatches: 1,
        label: "整卷一次生成",
        sectionIds: spec.sections.map((s) => s.id),
        startNo: 1,
        endNo: totalQ,
        expectedQuestions: totalQ,
        expectedPoints: summary.totalPoints ?? 0,
      },
    ];
  }

  const rawChunks: Array<{
    sectionIds: string[];
    titles: string[];
    startNo: number;
    endNo: number;
    questions: number;
    points: number;
  }> = [];

  let cur: (typeof rawChunks)[number] | null = null;

  for (let i = 0; i < spec.sections.length; i++) {
    const sec = spec.sections[i];
    const secSum = summary.sections[i];
    const qCount = secSum.count ?? 0;
    const pts = secSum.points ?? 0;
    const startNo = secSum.startNo ?? 1;
    const endNo = secSum.endNo ?? startNo;

    if (cur && cur.questions + qCount > maxQuestionsPerBatch && cur.sectionIds.length > 0) {
      rawChunks.push(cur);
      cur = null;
    }

    if (!cur) {
      cur = {
        sectionIds: [sec.id],
        titles: [secSum.title],
        startNo,
        endNo,
        questions: qCount,
        points: pts,
      };
    } else {
      cur.sectionIds.push(sec.id);
      cur.titles.push(secSum.title);
      cur.endNo = endNo;
      cur.questions += qCount;
      cur.points = Math.round((cur.points + pts) * 100) / 100;
    }
  }
  if (cur) rawChunks.push(cur);

  const totalBatches = rawChunks.length;
  return rawChunks.map((chunk, idx) => ({
    batchIndex: idx + 1,
    totalBatches,
    label: `第 ${idx + 1}/${totalBatches} 批：${chunk.titles.join(" + ")}`,
    sectionIds: chunk.sectionIds,
    startNo: chunk.startNo,
    endNo: chunk.endNo,
    expectedQuestions: chunk.questions,
    expectedPoints: chunk.points,
  }));
}
