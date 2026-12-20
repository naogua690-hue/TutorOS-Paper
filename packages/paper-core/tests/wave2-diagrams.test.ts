import test from "node:test";
import assert from "node:assert/strict";
import { parsePasteTextOffline } from "../src/parser.ts";
import { teachingBrief } from "../src/prompt.ts";

test("parsePasteTextOffline binds 图：<sha256> | <alt> to question and shared group", () => {
  const aid1 = "a".repeat(64);
  const aid2 = "b".repeat(64);
  const raw = [
    "标题：带图测试",
    "大题：读图题 | 简答题 | 5",
    "说明：根据图文作答。",
    "材料：",
    "下面是某地统计资料。",
    "材料结束",
    `图：${aid1} | 统计柱状图`,
    "1. 请分析变化趋势。",
    `图：${aid2} | 受力示意图`,
    "答案：先升后降",
    "解析：读图可得。",
    "组结束",
  ].join("\n");

  const res = parsePasteTextOffline(raw, { subject_id: "zj_social" });
  const grp = res.draft.sections[0].groups[0];
  assert.deepEqual(grp.media, [{ type: "image", asset_id: aid1, alt: "统计柱状图" }]);
  assert.deepEqual(grp.questions[0].media, [{ type: "image", asset_id: aid2, alt: "受力示意图" }]);
  assert.equal(res.summary.unparsed_count, 0);

  // Stray image line goes to unparsed_blocks
  const stray = parsePasteTextOffline(`标题：游离图\n图：${aid1} | 游离\n`);
  assert.equal(stray.summary.unparsed_count, 1);

  // Non-SHA256 图： line is not falsely treated as an asset binding
  const invalid = parsePasteTextOffline("标题：普通文本\n大题：填空 | 填空题 | 2\n1. 见下图。\n图：not-a-hash | 说明\n答案：A\n");
  assert.deepEqual(invalid.draft.sections[0].groups[0].questions[0].media, []);
  assert.equal(invalid.summary.unparsed_count, 1);
});

test("teachingBrief adds concise on-demand diagram hints only for math, science, and social", () => {
  const mathBrief = teachingBrief("几何证明", ["学科：数学"]);
  const physBrief = teachingBrief("受力分析", ["学科：物理"]);
  const sciBrief = teachingBrief("实验数据分析", ["学科：科学"]);
  const socialBrief = teachingBrief("人口变化", ["学科：社会"]);
  const engBrief = teachingBrief("一般过去时", ["学科：英语"]);
  const zhBrief = teachingBrief("现代文阅读", ["学科：语文"]);

  assert.match(mathBrief, /triangle/);
  assert.match(mathBrief, /禁标待证/);
  assert.match(physBrief, /force_diagram/);
  assert.match(sciBrief, /force_diagram/);
  assert.match(socialBrief, /pie/);
  assert.doesNotMatch(engBrief, /force_diagram|triangle/);
  assert.doesNotMatch(zhBrief, /force_diagram|triangle/);
});
