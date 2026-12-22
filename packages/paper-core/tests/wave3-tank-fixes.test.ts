import test from "node:test";
import assert from "node:assert/strict";
import { buildAiQuestionPrompt } from "../src/prompt.ts";

test("W3-01: English prompt enforces inline blanks in cloze passages", () => {
  const prompt = buildAiQuestionPrompt({
    subjectId: "english",
    grade: "七年级",
    topic: "校园生活",
    mode: "blueprint",
    sections: [{ sectionType: "cloze", count: 5, scoreEach: 2 }],
  });
  assert.ok(
    prompt.includes("完形填空（cloze）短文 passage 中必须把每题对应答案词挖空为 (1)____…(N)____"),
    "English prompt must require inline blanks for cloze passages"
  );
  assert.ok(
    prompt.includes("严禁将答案词原样留在短文中"),
    "English prompt must forbid leaking cloze answer words in the passage"
  );
});

test("W3-02: Chinese prompt enforces polyphonic pinyin and collocation distractor redlines", () => {
  const prompt = buildAiQuestionPrompt({
    subjectId: "chinese",
    grade: "三年级",
    topic: "字词句基础",
    mode: "blueprint",
    sections: [{ sectionType: "choice", count: 4, scoreEach: 3 }],
  });
  assert.ok(
    prompt.includes("严禁在选项中给考查字加注括号拼音"),
    "Chinese prompt must forbid bracketed pinyin on tested polyphonic characters"
  );
  assert.ok(
    prompt.includes("【假】期"),
    "Chinese prompt must demonstrate 【】 marking for tested characters"
  );
  assert.ok(
    prompt.includes("明亮的眼睛") && prompt.includes("美丽的教室"),
    "Chinese prompt must forbid treating standard collocations as wrong distractors"
  );
});
