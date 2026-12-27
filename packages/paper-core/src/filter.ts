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
  passageHasInlineBlanks,
  stripLeadingSectionNumeral,
} from "./constants.ts";
import { computeNumbering, resolvePassageBlanks, PASSAGE_BLANK_RE } from "./numbering.ts";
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
  if (hasTeacherSection(doc)) throw Error("独立参考答案区或听力稿混入题目，请先分卷再导出。");
  return projectSafeDocument(doc, audience);
}

export function hasTeacherSection(doc: PaperDocument): boolean {
  const key = /^(?:参考答案|答案(?:与|及)?解析|答案汇总|评分标准|听力(?:录音稿?|原文|材料|稿)|录音稿)(?:[与及和、].{1,18}|[（(].{1,20}[）)])?[：:]?$/;
  const mixed = (s: string) => s?.split(/\r?\n/).some(line => key.test(stripLeadingSectionNumeral(line.trim().replace(/[*#]/g, ""))));
  for (const sec of doc.sections) {
    if (mixed(sec.title) || sec.groups.some(g => mixed(g.passage_body) || g.questions.some(q => mixed(q.stem))))
      return true;
  }
  return false;
}

function projectSafeDocument(doc: PaperDocument, audience: Audience): FilteredPaperSnapshot {
  const numbering = computeNumbering(doc);
  let qNo = 0;

  const sections: FilteredSection[] = doc.sections.map((sec, sIdx) => {
    let direction = sec.student_direction;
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

      let passage = grp.passage_body;
      if (passage && sec.section_type === "task_reading") {
        const last = questions[questions.length - 1];
        const slots = [...passage.matchAll(PASSAGE_BLANK_RE)];
        const tail = slots[slots.length - 1];
        if (last && !last.options.length && /[?？]|回答|简述|说明理由/.test(last.stem) && !passageHasInlineBlanks(last.stem)) {
          const base = slots[0]?.[1] || slots[0]?.[2] || slots[0]?.[3];
          if (tail && [1,firstNo].includes(Number(base)) && slots.length === questions.length &&
              slots.every((m,i) => Number(m[1] || m[2] || m[3]) === Number(base) + i) &&
              /^[\s。.]*$/.test(passage.slice(tail.index! + tail[0].length))) {
            passage = passage.slice(0, tail.index).trimEnd();
          }
          if (direction && sec.groups.length === 1)
            direction = direction.replace(/第\s*(\d+)\s*题/g, (m,n) => Number(n) === questions.length ? "第" + qNo + "题" : m);
        }
      }
      if (sec.section_type === "grammar" && direction && grp.questions.some(q =>
          q.answers.some(a => a.trim().split(/\s+/).length > 1) &&
          /[_＿]{2,}\s*[（(][a-z][a-z,，'’/ -]*[)）]/i.test(q.stem || ""))) {
        direction = direction.replace(/每空(?:只|仅)?(?:填|限填|填入|限)?(?:一|1)(?:个)?(?:单)?词/, "无提示词的空只填一词，有提示词的空可填多词");
      }
      const resolvedPassage =
        audience === "student"
          ? resolvePassageBlanks(passage, sec.section_type, firstNo, questions.length)
          : passage;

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
      student_direction: direction,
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
