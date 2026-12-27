import assert from "node:assert/strict";
import test from "node:test";
import { parsePasteTextOffline } from "../src/parsing/parser.ts";
import { hasBoundTable } from "../src/authoring/tier.ts";
import { snapshotToTypstSource } from "../src/typst.ts";

const SAMPLE_2B_REPLY = `大题：书面表达 | 书面表达 | 20
说明：作答要求
61. 假设你是李华，学校英语报正在征集“社区周末行动”短文。请以“A Weekend in My Community”为题，写一篇英语短文，介绍你的周末社区安排。内容包括：1. 周六上午你打算在社区做什么；2. 周日下午你打算和谁去哪里做什么；3. 你这样安排的原因或感受。要求：使用be going to表达计划；词数60—80词；文中不得出现真实姓名和校名；书写规范。
答案：评分要点（合计20分）
1. 内容要点（5分）：完整写出周六上午的社区活动、周日下午的安排，以及安排原因或感受。
2. 语法表达（5分）：正确使用be going to表达计划，句子基本正确、意思清楚。
3. 篇章结构（4分）：有标题，按时间顺序组织内容，语句连贯。
4. 词数控制（3分）：全文60—80词。
5. 姓名校名规范（2分）：文中不出现真实姓名和校名。
6. 书写规范（1分）：拼写、大小写和标点基本规范。

参考范文：
A Weekend in My Community
This weekend, I am going to do some things in my community. On Saturday morning, I am going to clean the small park with my classmates. We can pick up rubbish and put it into the bins. On Sunday afternoon, I am going to go to the community library with my sister. We are going to read books and help put books in order. I feel happy because I can make our community clean and nice.
解析：范文正文共76词，不含标题，符合60—80词要求。范文依次写出周六上午和同学打扫小公园、周日下午和姐姐去社区图书馆看书并整理图书，以及“让社区干净美好”的感受，内容要点齐全。文中多次正确使用“am/is/are going to”表达周末计划，句子简单清楚，按时间顺序展开，未出现真实姓名和校名，书写规范。评分时按六条评分要点分别给分，分值相加为20分，不另设嵌套扣分拆行。
组结束`;

test("TS parser preserves 2B writing rubric, model essay, and explanation", () => {
  const res = parsePasteTextOffline(SAMPLE_2B_REPLY, { subject_id: "english" });
  assert.deepEqual(
    res.draft.unparsed_blocks.map((b) => b.raw.trim()).filter((t) => t !== "组结束"),
    [],
  );
  const qs = res.draft.sections.flatMap((s) => s.groups.flatMap((g) => g.questions));
  assert.equal(qs.length, 1);
  const q = qs[0];
  assert.equal(q.qtype, "writing");
  assert.equal(q.rubric.length, 6);
  assert.equal(q.answers.length, 1);
  assert.ok(q.answers[0].startsWith("A Weekend in My Community\nThis weekend"));
  const body = q.answers[0].split("\n").slice(1).join(" ");
  assert.equal((body.match(/[A-Za-z]+/g) ?? []).length, 76);
  assert.ok(q.explanation.startsWith("范文正文共76词"));
});

test("hasBoundTable recognizes multi-column markdown pipe table without separator row", () => {
  assert.equal(
    hasBoundTable(
      {
        id: "q_5",
        qtype: "short_answer",
        stem: "具体组成如下表。\n|支路|串联组成|\n|1|L1与R1|\n|2|L2与R2|\n|3|L3与R3|",
        options: [],
        answers: [],
        explanation: "",
        subparts: [],
        rubric: [],
        media: [],
      },
      { id: "grp_5", passage_body: "", media: [], questions: [] },
    ),
    true,
  );
  assert.equal(
    hasBoundTable(
      {
        id: "q_6",
        qtype: "short_answer",
        stem: "具体组成如下表，请计算。",
        options: [],
        answers: [],
        explanation: "",
        subparts: [],
        rubric: [],
        media: [],
      },
      { id: "grp_6", passage_body: "", media: [], questions: [] },
    ),
    false,
  );
});

test("Typst renders varnothing as ∅ and includes meta.minutes in header", () => {
  const typ = snapshotToTypstSource({
    audience: "student",
    total_score: 20,
    meta: { title: "测试卷", subject_id: "math", minutes: 15 },
    sections: [
      {
        id: "sec_1",
        title: "填空题",
        display_heading: "一、填空题",
        section_type: "fill",
        groups: [
          {
            id: "grp_1",
            passage_body: "",
            media: [],
            questions: [
              {
                id: "q_1",
                qtype: "fill",
                stem: "解集为 $\\varnothing$",
                options: [],
                answers: [],
                explanation: "",
                subparts: [],
                rubric: [],
                media: [],
              },
            ],
          },
        ],
      },
    ],
  } as any);
  assert.ok(typ.includes("15 分钟"));
  assert.ok(typ.includes("∅"));
});
