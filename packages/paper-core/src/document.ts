/**
 * Immutable PaperDocument 1.0 edit commands.
 * Pure TypeScript: zero DOM, zero Node, zero platform-specific code.
 */

import type {
  MediaItem,
  OptionKey,
  PaperDocument,
  PaperMeta,
  PaperSection,
  Question,
  QuestionGroup,
  QuestionOption,
  QuestionPart,
} from "./types.ts";

const OPTION_KEYS: OptionKey[] = ["A", "B", "C", "D", "E", "F", "G", "H"];

let idSeq = 0;

export function generateEntityId(prefix: string): string {
  idSeq += 1;
  const timePart = Date.now().toString(36);
  const seqPart = idSeq.toString(36);
  return `${prefix}_${timePart}_${seqPart}`;
}

export function createEmptyQuestion(qtype = "choice"): Question {
  const isChoice = qtype === "choice" || qtype === "reading" || qtype === "cloze";
  return {
    id: generateEntityId("q"),
    qtype,
    stem: "",
    options: isChoice
      ? [
          { key: "A", text: "" },
          { key: "B", text: "" },
          { key: "C", text: "" },
          { key: "D", text: "" },
        ]
      : [],
    answers: [],
    explanation: "",
    subparts: [],
    rubric: [],
    media: [],
  };
}

export function createEmptyGroup(qtype = "choice"): QuestionGroup {
  return {
    id: generateEntityId("grp"),
    passage_body: "",
    media: [],
    questions: [createEmptyQuestion(qtype)],
  };
}

export function createEmptySection(
  title = "选择题",
  sectionType = "choice",
  scoreEach = 3
): PaperSection {
  return {
    id: generateEntityId("sec"),
    title,
    section_type: sectionType,
    score_each: scoreEach,
    student_direction: "",
    groups: [createEmptyGroup(sectionType)],
  };
}

export function createEmptyDraft(subjectId = "math", title = "未命名试卷"): PaperDocument {
  return {
    schema_version: "1.0",
    meta: {
      id: generateEntityId("paper"),
      title,
      subject_id: subjectId,
      print_profile: { preset: "a4_1", show_binding_line: false },
      revision: 1,
      version_digest: "0".repeat(64),
      updated_at: new Date().toISOString(),
    },
    sources: [],
    sections: [],
    unparsed_blocks: [],
  };
}

export function updateMeta(
  doc: PaperDocument,
  patch: Partial<Omit<PaperMeta, "print_profile">> & {
    print_profile?: Partial<PaperMeta["print_profile"]>;
  }
): PaperDocument {
  const { print_profile, ...rest } = patch;
  return {
    ...doc,
    meta: {
      ...doc.meta,
      ...rest,
      print_profile: print_profile
        ? { ...doc.meta.print_profile, ...print_profile }
        : doc.meta.print_profile,
    },
  };
}

export function addSection(
  doc: PaperDocument,
  partial?: Partial<Pick<PaperSection, "title" | "section_type" | "score_each" | "student_direction">>
): PaperDocument {
  const secType = partial?.section_type ?? "choice";
  const section = createEmptySection(
    partial?.title ?? "新大题",
    secType,
    partial?.score_each ?? 3
  );
  if (partial?.student_direction !== undefined) {
    section.student_direction = partial.student_direction;
  }
  return {
    ...doc,
    sections: [...doc.sections, section],
  };
}

export function updateSection(
  doc: PaperDocument,
  sectionId: string,
  patch: Partial<Omit<PaperSection, "id" | "groups">>
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) =>
      sec.id === sectionId ? { ...sec, ...patch } : sec
    ),
  };
}

export function deleteSection(doc: PaperDocument, sectionId: string): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.filter((sec) => sec.id !== sectionId),
  };
}

export function moveSection(
  doc: PaperDocument,
  sectionId: string,
  delta: -1 | 1
): PaperDocument {
  const idx = doc.sections.findIndex((s) => s.id === sectionId);
  if (idx === -1) return doc;
  const target = idx + delta;
  if (target < 0 || target >= doc.sections.length) return doc;
  const next = [...doc.sections];
  const [moved] = next.splice(idx, 1);
  next.splice(target, 0, moved);
  return { ...doc, sections: next };
}

export function addGroup(
  doc: PaperDocument,
  sectionId: string,
  partial?: Partial<Pick<QuestionGroup, "passage_body" | "word_bank" | "task_options">>
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      const grp = createEmptyGroup(sec.section_type);
      if (partial?.passage_body !== undefined) grp.passage_body = partial.passage_body;
      if (partial?.word_bank !== undefined) grp.word_bank = partial.word_bank;
      if (partial?.task_options !== undefined) grp.task_options = partial.task_options;
      return { ...sec, groups: [...sec.groups, grp] };
    }),
  };
}

export function updateGroup(
  doc: PaperDocument,
  sectionId: string,
  groupId: string,
  patch: Partial<Omit<QuestionGroup, "id" | "questions">>
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      return {
        ...sec,
        groups: sec.groups.map((grp) =>
          grp.id === groupId ? { ...grp, ...patch } : grp
        ),
      };
    }),
  };
}

export function deleteGroup(
  doc: PaperDocument,
  sectionId: string,
  groupId: string
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      return { ...sec, groups: sec.groups.filter((g) => g.id !== groupId) };
    }),
  };
}

export function addQuestion(
  doc: PaperDocument,
  sectionId: string,
  groupId: string,
  partial?: Partial<Omit<Question, "id">>,
  after = Infinity
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      return {
        ...sec,
        groups: sec.groups.map((grp) => {
          if (grp.id !== groupId) return grp;
          const q = { ...createEmptyQuestion(sec.section_type), ...partial };
          const questions = [...grp.questions];
          questions.splice(after + 1, 0, q);
          return { ...grp, questions };
        }),
      };
    }),
  };
}

export function updateQuestion(
  doc: PaperDocument,
  sectionId: string,
  groupId: string,
  questionId: string,
  patch: Partial<Omit<Question, "id">>
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      return {
        ...sec,
        groups: sec.groups.map((grp) => {
          if (grp.id !== groupId) return grp;
          return {
            ...grp,
            questions: grp.questions.map((q) =>
              q.id === questionId ? { ...q, ...patch } : q
            ),
          };
        }),
      };
    }),
  };
}

export function deleteQuestion(
  doc: PaperDocument,
  sectionId: string,
  groupId: string,
  questionId: string
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      const target = sec.groups.find((g) => g.id === groupId);
      if (!target || !target.questions.some((q) => q.id === questionId)) return sec;
      const groups = sec.groups
        .map((grp) => {
          if (grp.id !== groupId) return grp;
          return {
            ...grp,
            questions: grp.questions.filter((q) => q.id !== questionId),
          };
        })
        .filter((grp) => {
          if (grp.id !== groupId) return true;
          if (grp.questions.length > 0 || hasMaterial(grp)) return true;
          return sec.groups.length <= 1;
        });
      return { ...sec, groups };
    }),
  };
}

export function hasMaterial(group: QuestionGroup): boolean {
  return Boolean(group.passage_body.trim() || group.media.length ||
    group.word_bank?.length || group.task_options?.length);
}

export function moveGroup(doc: PaperDocument, sectionId: string, groupId: string, delta: -1 | 1) {
  const section = doc.sections.find(s => s.id === sectionId);
  if (!section) return doc;
  const groups = [...section.groups];
  const index = groups.findIndex(g => g.id === groupId);
  if (index < 0 || !groups[index + delta]) return doc;
  groups.splice(index + delta, 0, ...groups.splice(index, 1));
  return { ...doc, sections: doc.sections.map(s => s === section ? { ...s, groups } : s) };
}

// A material boundary can only be crossed by moving the whole group.
export function adjacentQuestion(sec: PaperSection, groupIndex: number, index: number, delta: -1 | 1) {
  const group = sec.groups[groupIndex];
  if (!group?.questions[index]) return;
  if (group.questions[index + delta]) return { group, index: index + delta };
  if (hasMaterial(group)) return;
  for (let i = groupIndex + delta; sec.groups[i]; i += delta) {
    const next = sec.groups[i];
    if (hasMaterial(next)) return;
    if (next.questions.length) return { group: next, index: delta > 0 ? 0 : next.questions.length - 1 };
  }
}

export function moveQuestion(
  doc: PaperDocument, sectionId: string, groupId: string, questionId: string, delta: -1 | 1
): PaperDocument {
  const sec = doc.sections.find(s => s.id === sectionId);
  if (!sec) return doc;
  const gi = sec.groups.findIndex(g => g.id === groupId);
  const from = sec.groups[gi];
  if (!from) return doc;
  const index = from.questions.findIndex(q => q.id === questionId);
  const to = adjacentQuestion(sec, gi, index, delta);
  if (!to) return doc;
  const groups = sec.groups.map(group => {
    if (group !== from && group !== to.group) return group;
    const questions = [...group.questions];
    if (group === from) questions[index] = to.group.questions[to.index];
    if (group === to.group) questions[to.index] = from.questions[index];
    return { ...group, questions };
  });
  return { ...doc, sections: doc.sections.map(s => s === sec ? { ...s, groups } : s) };
}

export function addOption(
  doc: PaperDocument,
  sectionId: string,
  groupId: string,
  questionId: string,
  text = ""
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      return {
        ...sec,
        groups: sec.groups.map((grp) => {
          if (grp.id !== groupId) return grp;
          return {
            ...grp,
            questions: grp.questions.map((q) => {
              if (q.id !== questionId || q.options.length >= OPTION_KEYS.length) return q;
              const nextKey = OPTION_KEYS[q.options.length];
              const nextOptions: QuestionOption[] = [...q.options, { key: nextKey, text }];
              return { ...q, options: nextOptions };
            }),
          };
        }),
      };
    }),
  };
}

export function addSubpart(
  doc: PaperDocument,
  sectionId: string,
  groupId: string,
  questionId: string,
  partial?: Partial<Omit<QuestionPart, "id">>
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      return {
        ...sec,
        groups: sec.groups.map((grp) => {
          if (grp.id !== groupId) return grp;
          return {
            ...grp,
            questions: grp.questions.map((q) => {
              if (q.id !== questionId) return q;
              const part: QuestionPart = {
                id: generateEntityId("sub"),
                stem: partial?.stem ?? "",
                answers: partial?.answers ?? [],
                media: partial?.media ?? [],
                ...(partial?.points_value !== undefined
                  ? { points_value: partial.points_value }
                  : {}),
              };
              return { ...q, subparts: [...q.subparts, part] };
            }),
          };
        }),
      };
    }),
  };
}

export function addQuestionMedia(
  doc: PaperDocument,
  sectionId: string,
  groupId: string,
  questionId: string,
  item: MediaItem
): PaperDocument {
  return {
    ...doc,
    sections: doc.sections.map((sec) => {
      if (sec.id !== sectionId) return sec;
      return {
        ...sec,
        groups: sec.groups.map((grp) => {
          if (grp.id !== groupId) return grp;
          return {
            ...grp,
            questions: grp.questions.map((q) =>
              q.id === questionId ? { ...q, media: [...q.media, item] } : q
            ),
          };
        }),
      };
    }),
  };
}

export function assignUnparsedBlockToGroup(
  doc: PaperDocument,
  blockIndex: number,
  targetSectionId: string,
  targetGroupId: string
): PaperDocument {
  const block = doc.unparsed_blocks[blockIndex];
  if (!block) return doc;
  const remaining = doc.unparsed_blocks.filter((_, idx) => idx !== blockIndex);
  return {
    ...addQuestion(doc, targetSectionId, targetGroupId, {
      stem: block.raw.trim(),
      span: block.span,
    }),
    unparsed_blocks: remaining,
  };
}

export function dismissUnparsedBlock(
  doc: PaperDocument,
  blockIndex: number
): PaperDocument {
  if (blockIndex < 0 || blockIndex >= doc.unparsed_blocks.length) return doc;
  return {
    ...doc,
    unparsed_blocks: doc.unparsed_blocks.filter((_, idx) => idx !== blockIndex),
  };
}
