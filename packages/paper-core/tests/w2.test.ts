import test from "node:test";
import assert from "node:assert/strict";
import { filterMediaForAudience } from "../src/filter.ts";
import { parsePasteTextOffline } from "../src/parser.ts";

test("table preserves pair, legacy image breaks it", () => {
  const media = ["【学生题图】甲", "", "【教师解析图】乙", "【学生题图】丙", "旧图", "【教师解析图】丁"]
    .map((alt, i) => alt ? {type: "image", alt, asset_id: String(i)} : {type: "table", rows: [["x"]]});
  for (const audience of ["student", "teacher", "teacher_quick"]) {
    assert.deepEqual(filterMediaForAudience(media, audience).map(x => x.asset_id ?? "table"),
      audience === "student" ? ["0","table","3","4"] : ["table","2","3","4","5"]);
  }
});

for (const expr of ["$a$$b$", "$a$$$b|c$$", "$$a|b$$", "$a\\$b$"]) test(expr, () => {
  const { draft } = parsePasteTextOffline("大题：" + expr + "|general|5\n1. Q");
  assert.equal(draft.sections[0].title, expr);
});
