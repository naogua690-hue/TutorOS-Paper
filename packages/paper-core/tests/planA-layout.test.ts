import test from "node:test";
import assert from "node:assert/strict";

import { compilePaperSpec } from "../src/authoring/compileSpec.ts";
import { extractDurationMinutes } from "../src/paperDisplay.ts";
import { snapshotToTypstSource } from "../src/typst.ts";
import type { FilteredPaperSnapshot } from "../src/types.ts";

test("extractDurationMinutes handles common Chinese exam time expressions", () => {
  assert.equal(
    extractDurationMinutes("温州七年级下册英语期末模拟卷，满分100分，考试时间90分钟"),
    90,
  );
  assert.equal(extractDurationMinutes("小学数学四年级练习，时间70分钟"), 70);
  assert.equal(extractDurationMinutes("课堂练习，控制在45分钟内"), 45);
  assert.equal(extractDurationMinutes("考试时间1.5小时"), 90);
  assert.equal(extractDurationMinutes("建议用时1小时30分钟"), 90);
  assert.equal(extractDurationMinutes("90分钟"), 90);
  assert.equal(extractDurationMinutes("九上数学期中复习卷，满分120分"), undefined);
  assert.equal(extractDurationMinutes("0分钟"), undefined);
  assert.equal(extractDurationMinutes("700分钟"), undefined);
});

test("compilePaperSpec extracts minutes and prefers explicit input.minutes", () => {
  const { spec: fromReq } = compilePaperSpec({
    subjectId: "english",
    grade: "七年级下册",
    region: "浙江温州",
    requirement: "满分100分，考试时间90分钟，难度中等偏基础。",
  });
  assert.equal(fromReq.minutes, 90);

  const { spec: explicit } = compilePaperSpec({
    subjectId: "math",
    grade: "四年级",
    requirement: "时间70分钟，基础练习。",
    minutes: 60,
  });
  assert.equal(explicit.minutes, 60);

  const { spec: noTime } = compilePaperSpec({
    subjectId: "math",
    grade: "九年级上册",
    requirement: "九上数学期中复习卷，满分120分。",
  });
  assert.equal(noTime.minutes, undefined);
});

test("snapshotToTypstSource renders minutes and suppresses A.A-E.E task_reading placeholders", () => {
  const makeSnapshot = (
    audience: "student" | "teacher",
    minutes?: number,
    placeholder = true,
  ): FilteredPaperSnapshot => {
    const opts = placeholder
      ? [
          { key: "A", text: "A" },
          { key: "B", text: "B" },
          { key: "C", text: "C" },
          { key: "D", text: "D" },
          { key: "E", text: "E" },
        ]
      : [
          { key: "A", text: "Stay calm." },
          { key: "B", text: "Run away." },
          { key: "C", text: "Ask for help." },
        ];
    return {
      audience,
      total_score: 10,
      meta: {
        title: "七下英语模拟卷",
        subject_id: "english",
        grade: "七年级",
        ...(minutes !== undefined ? { minutes } : {}),
        print_profile: { preset: "a4_1", show_binding_line: false },
      },
      sections: [
        {
          id: "sec_2",
          title: "任务型阅读",
          section_type: "task_reading",
          display_heading: "一、任务型阅读（共 10 分）",
          groups: [
            {
              id: "grp_5",
              passage_body:
                "We are going to clean the garden. (16)______\n(17)______\nOptions:\nA. We are going to buy some flower seeds first.\nB. We can also help them clean their rooms.\nC. We are going to pick up all the rubbish.\nD. Some of us are good at singing.\nE. They are going to be very happy.",
              media: [],
              questions: [
                {
                  id: "q_16",
                  qtype: "choice",
                  stem: "Choose the best sentence for blank (1).",
                  options: opts,
                  answers: audience === "teacher" ? ["C"] : [],
                  subparts: [],
                  rubric: [],
                  media: [],
                },
                {
                  id: "q_17",
                  qtype: "choice",
                  stem: "Choose the best sentence for blank (2).",
                  options: opts,
                  answers: audience === "teacher" ? ["A"] : [],
                  subparts: [],
                  rubric: [],
                  media: [],
                },
                {
                  id: "q_20",
                  qtype: "task_reading",
                  stem: "What do you think of the plan? Why?",
                  options: [],
                  answers: audience === "teacher" ? ["It is great."] : [],
                  subparts: [],
                  rubric: [],
                  media: [],
                },
              ],
            },
          ],
        },
      ],
    } as FilteredPaperSnapshot;
  };

  const stuTyp = snapshotToTypstSource(makeSnapshot("student", 90, true));
  assert.match(stuTyp, /时长：90 分钟/);
  assert.match(stuTyp, /建议时长：90 分钟/);
  assert.doesNotMatch(stuTyp, /A\.\s*A/);
  assert.doesNotMatch(stuTyp, /Choose the best sentence for blank \(1\)/);
  assert.match(stuTyp, /A\. We are going to buy some flower seeds first\./);
  assert.match(stuTyp, /What do you think of the plan\? Why\?/);

  const teaTyp = snapshotToTypstSource(makeSnapshot("teacher", 90, true));
  assert.match(teaTyp, /建议时长：90 分钟/);

  const noMinTyp = snapshotToTypstSource(makeSnapshot("student", undefined, true));
  assert.doesNotMatch(noMinTyp, /分钟/);

  const realOptsTyp = snapshotToTypstSource(makeSnapshot("student", 90, false));
  assert.match(realOptsTyp, /A\. Stay calm\./);
  assert.match(realOptsTyp, /B\. Run away\./);
});
