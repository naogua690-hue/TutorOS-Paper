/**
 * Strict whitelist audience projection (student / teacher / teacher_quick).
 * Guarantees zero answer/explanation/rubric leakage into student outputs.
 */

import {
  formatSectionHeading,
  isBinaryTfOptions,
  isTrueFalseQuestion,
  mapTfAnswerFromOptions,
  normalizeTrueFalseStem,
  stripLeadingSectionNumeral,
} from "./constants.ts";
import { computeNumbering, resolvePassageBlanks } from "./numbering.ts";
import type {
  Audience,
  FilteredGroup,
  FilteredPaperSnapshot,
  FilteredQuestion,
  FilteredSection,
  PaperDocument,
} from "./types.ts";

import {captionOnly,displayLayer} from "./overlay.ts";
const STUDENT_ONLY_IMG_PREFIX = "【学生题图】";
const TEACHER_ONLY_IMG_PREFIX = "【教师解析图】";

export function mediaLabel(value = "") {
  const alt = captionOnly(value).trimStart();
  const prefix = [TEACHER_ONLY_IMG_PREFIX, STUDENT_ONLY_IMG_PREFIX].find(p => alt.startsWith(p)) ?? "";
  return { prefix, caption: alt.slice(prefix.length).trimStart() };
}

export function withCaption(original: string | undefined, caption: string) {
  return mediaLabel(original).prefix + captionOnly(caption).replace(/^\s*(?:【学生题图】|【教师解析图】)+/, "") + (original??"").slice(captionOnly(original??"").length);
}

export function filterMediaForAudience(
  media: PaperDocument["sections"][number]["groups"][number]["media"],
  audience: Audience
) {
  const out: Array<
    | { type: "table"; rows: string[][] }
    | { type: "image"; asset_id: string; alt: string; overlay?:import("./overlay.ts").RenderLayer }
  > = [];
  for (const [index, m] of media.entries()) {
    if (m.type === "table") {
      out.push({ type: "table", rows: m.rows.map((r) => [...r]) });
      continue;
    }
    const alt = captionOnly(m.alt??"").trimStart() || "题图";
    const isT = alt.startsWith(TEACHER_ONLY_IMG_PREFIX);
    const isS = alt.startsWith(STUDENT_ONLY_IMG_PREFIX);
    if (audience === "student") {
      if (isT) continue;
      const clean = isS ? alt.slice(STUDENT_ONLY_IMG_PREFIX.length).trim() || "题图" : alt;
      out.push({ type: "image", asset_id: m.asset_id, alt: clean, ...displayLayer(m,audience) });
    } else {
      // Tables do not interrupt a pair. An untagged image does.
      let j = index + 1;
      while (isS && media[j]?.type === "table") j++;
      const next = media[j];
      if (isS && next?.type === "image" && mediaLabel(next.alt).prefix === TEACHER_ONLY_IMG_PREFIX) continue;
      const clean = alt
        .replace(TEACHER_ONLY_IMG_PREFIX, "")
        .replace(STUDENT_ONLY_IMG_PREFIX, "")
        .trim() || "题图";
      out.push({ type: "image", asset_id: m.asset_id, alt: clean, ...displayLayer(m,audience) });
    }
  }
  return out;
}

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
        const isTf = isTrueFalseQuestion(q, sec.section_type);
        const stripOpts = isTf && isBinaryTfOptions(q.options);
        const base: FilteredQuestion = {
          id: q.id,
          qtype: isTf ? "true_false" : q.qtype,
          stem: audience === "student" && isTf ? normalizeTrueFalseStem(q.stem) : q.stem,
          options: stripOpts ? [] : q.options.map((opt) => ({ key: opt.key, text: opt.text })),
          media: filterMediaForAudience(q.media, audience),
          subparts: q.subparts.map((part) => {
            const pBase: FilteredQuestion["subparts"][number] = {
              id: part.id,
              stem: part.stem,
              media: filterMediaForAudience(part.media, audience),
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
          base.answers = stripOpts
            ? q.answers.map((a) => mapTfAnswerFromOptions(a, q.options))
            : [...q.answers];
          base.explanation = q.explanation;
          base.rubric = [...q.rubric];
        } else if (audience === "teacher_quick") {
          base.answers = stripOpts
            ? q.answers.map((a) => mapTfAnswerFromOptions(a, q.options))
            : [...q.answers];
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
        media: filterMediaForAudience(grp.media, audience),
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
