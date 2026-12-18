/**
 * Strict whitelist audience projection (student / teacher / teacher_quick).
 * Guarantees zero answer/explanation/rubric leakage into student outputs.
 */

import { formatSectionHeading, stripLeadingSectionNumeral } from "./constants.ts";
import { computeNumbering, resolvePassageBlanks } from "./numbering.ts";
import type {
  Audience,
  FilteredGroup,
  FilteredPaperSnapshot,
  FilteredQuestion,
  FilteredSection,
  PaperDocument,
} from "./types.ts";

export function projectDocumentForAudience(
  doc: PaperDocument,
  audience: Audience
): FilteredPaperSnapshot {
  const numbering = computeNumbering(doc);
  let qNo = 0;

  const sections: FilteredSection[] = doc.sections.map((sec, sIdx) => {
    const groups: FilteredGroup[] = sec.groups.map((grp) => {
      const firstNo = qNo + 1;
      const questions: FilteredQuestion[] = grp.questions.map((q) => {
        qNo += 1;
        const base: FilteredQuestion = {
          id: q.id,
          qtype: q.qtype,
          stem: q.stem,
          options: q.options.map((opt) => ({ key: opt.key, text: opt.text })),
          media: q.media.map((m) =>
            m.type === "table"
              ? { type: "table", rows: m.rows.map((r) => [...r]) }
              : { type: "image", asset_id: m.asset_id, alt: m.alt }
          ),
          subparts: q.subparts.map((part) => {
            const pBase: FilteredQuestion["subparts"][number] = {
              id: part.id,
              stem: part.stem,
              media: part.media.map((m) =>
                m.type === "table"
                  ? { type: "table", rows: m.rows.map((r) => [...r]) }
                  : { type: "image", asset_id: m.asset_id, alt: m.alt }
              ),
            };
            if (part.points_value !== undefined) {
              pBase.points_value = part.points_value;
            }
            if (audience !== "student") {
              pBase.answers = [...part.answers];
            }
            return pBase;
          }),
        };

        if (q.points_value !== undefined) {
          base.points_value = q.points_value;
        }
        if (q.answer_lines !== undefined) {
          base.answer_lines = q.answer_lines;
        }

        if (audience === "teacher") {
          base.answers = [...q.answers];
          base.explanation = q.explanation;
          base.rubric = [...q.rubric];
        } else if (audience === "teacher_quick") {
          base.answers = [...q.answers];
          base.rubric = [...q.rubric];
        }
        return base;
      });

      const resolvedPassage =
        audience === "student"
          ? resolvePassageBlanks(grp.passage_body, sec.section_type, firstNo, questions.length)
          : grp.passage_body;

      const projectedGroup: FilteredGroup = {
        id: grp.id,
        passage_body: resolvedPassage,
        media: grp.media.map((m) =>
          m.type === "table"
            ? { type: "table", rows: m.rows.map((r) => [...r]) }
            : { type: "image", asset_id: m.asset_id, alt: m.alt }
        ),
        questions,
      };
      if (grp.word_bank && grp.word_bank.length > 0) {
        projectedGroup.word_bank = [...grp.word_bank];
      }
      if (grp.task_options && grp.task_options.length > 0) {
        projectedGroup.task_options = [...grp.task_options];
      }
      return projectedGroup;
    });

    const projectedSection: FilteredSection = {
      id: sec.id,
      title: sec.title,
      clean_title: stripLeadingSectionNumeral(sec.title) || `大题 ${sIdx + 1}`,
      display_heading: formatSectionHeading(sIdx, sec.title),
      section_type: sec.section_type,
      student_direction: sec.student_direction,
      groups,
    };
    if (sec.score_each !== undefined) {
      projectedSection.score_each = sec.score_each;
    }
    return projectedSection;
  });

  return {
    schema_version: "1.0",
    audience,
    meta: {
      ...doc.meta,
      print_profile: { ...doc.meta.print_profile },
    },
    total_score: numbering.totalScore,
    question_count: numbering.questionCount,
    sections,
  };
}
