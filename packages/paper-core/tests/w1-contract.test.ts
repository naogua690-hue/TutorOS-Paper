import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parsePasteTextOffline } from "../src/parser.ts";
import { sourceOffsets } from "../src/sourceOffsets.ts";
import { knownQuestionScore } from "../src/numbering.ts";

const cases = JSON.parse(readFileSync(new URL("../../../tests/golden/w1.json", import.meta.url), "utf8"));
for (const c of cases.paste) test("Golden paste " + c.title, () => {
  const header = "大题：" + c.title + "|general|5" + c.eol;
  const body = ["1. " + c.stem, "答案：" + c.answer, "评分：" + c.rubric].join(c.eol);
  const parsed = parsePasteTextOffline(header + body, {});
  const sec = parsed.draft.sections[0], q = sec.groups[0].questions[0];
  assert.deepEqual([sec.title, sec.score_each], [c.title, 5]);
  assert.deepEqual([q.stem, q.answers, q.rubric], [c.stem, c.answers, c.items]);
  assert.deepEqual(q.span, {source_id:"src_1", start:[...header].length, end:[...header + body].length});
  assert.deepEqual(parsed.summary.original_numbers, [1]);
  assert.equal(parsed.draft.unparsed_blocks.length, 0);
  const map = sourceOffsets(header + body);
  assert.equal(map.slice(q.span!.start, q.span!.end), body);
  assert.equal(map.toUtf16(q.span!.start), header.length);
});
for (const [points, each, parts, expected] of cases.scores) test("Golden score " + JSON.stringify([points,each,parts]), () => {
  assert.equal(knownQuestionScore({points_value:points, subparts:parts.map((points_value:number)=>({points_value}))} as any,
    {score_each:each} as any), expected);
});
