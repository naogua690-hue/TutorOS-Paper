import fs from "node:fs";
import path from "node:path";
import { performance } from "node:perf_hooks";
import { fileURLToPath } from "node:url";

import { projectDocumentForAudience } from "../../packages/paper-core/src/filter.ts";
import type { PaperDocument } from "../../packages/paper-core/src/types.ts";
import { generateMobileDocx } from "./ooxml-poc.ts";
import { snapshotToTypstSource } from "./typst-poc.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../..");
const OUT_DIR = path.join(__dirname, "out");
fs.mkdirSync(OUT_DIR, { recursive: true });

const sampleAssetId = "c357e1d5294ceac90e6cbcc3f39813146f9d3b137486e9dc76225005aaf35abd";
const assetPath = path.join(REPO_ROOT, "samples", "assets", `${sampleAssetId}.png`);
const assetBytes = new Uint8Array(fs.readFileSync(assetPath));

const m0Doc: PaperDocument = {
  schema_version: "1.0",
  meta: {
    id: "paper_m0_poc_01",
    title: "M0 移动端跨格式排版验证样题 (CJK + EN + OMML)",
    subject_id: "math",
    grade: "九年级",
    minutes: 15,
    print_profile: { preset: "a4_1", show_binding_line: false },
    revision: 1,
    version_digest: "0".repeat(64),
    updated_at: "2026-12-19T02:20:00Z",
  },
  sources: [],
  sections: [
    {
      id: "sec_m0_1",
      title: "一、综合探究题 (Comprehensive Task)",
      section_type: "solution",
      score_each: 12,
      student_direction: "Read the table and diagram carefully, then finish subparts (1) and (2).",
      groups: [
        {
          id: "grp_m0_1",
          passage_body: "",
          media: [],
          questions: [
            {
              id: "q_m0_1",
              qtype: "solution",
              stem: "如图，在 $\\triangle ABC$ 中，已知函数关系 $y = \\frac{x - 1}{2} + \\sqrt{x^2 + 1}$，且满足 $x \\le 4$。结合下表实验数据完成解答：",
              options: [],
              answers: ["综合结论：$y$ 随 $x$ 增大而单调递增。"],
              explanation: "由导数或单调性定义可知 $\\frac{x-1}{2}$ 与 $\\sqrt{x^2+1}$ 在 $x > 0$ 上均递增。",
              subparts: [
                {
                  id: "sub_m0_1",
                  stem: "当 $x = 3$ 时，计算 $y = \\frac{x - 1}{2} + \\sqrt{x^2 + 1}$ 的值。",
                  answers: ["$y = 1 + \\sqrt{10}$"],
                  points_value: 6,
                  media: [],
                },
                {
                  id: "sub_m0_2",
                  stem: "Explain why $AD \\perp BC$ gives $\\angle ADB = 90^\\circ$ in the figure.",
                  answers: ["By definition of perpendicularity, $\\angle ADB = 90^\\circ$."],
                  points_value: 6,
                  media: [],
                },
              ],
              rubric: ["正确代入求值 6 分", "几何推理规范 6 分"],
              media: [
                {
                  type: "image",
                  asset_id: sampleAssetId,
                  alt: "三角形ABC及高AD示意图",
                },
                {
                  type: "table",
                  rows: [
                    ["Sample / 次数", "x 值", "f(x) 观测"],
                    ["Trial 1", "0", "0.5"],
                    ["Trial 2", "3", "4.16"],
                  ],
                },
              ],
            },
          ],
        },
      ],
    },
  ],
  unparsed_blocks: [],
};

// Copy PNG into OUT_DIR for Typst compilation
fs.copyFileSync(assetPath, path.join(OUT_DIR, "diag.png"));

for (const audience of ["student", "teacher"] as const) {
  const t0 = performance.now();
  const snapshot = projectDocumentForAudience(m0Doc, audience);
  const docxBytes = generateMobileDocx(snapshot, { [sampleAssetId]: assetBytes });
  const docxMs = performance.now() - t0;

  const t1 = performance.now();
  const typSrc = snapshotToTypstSource(snapshot, { [sampleAssetId]: "diag.png" });
  const typMs = performance.now() - t1;

  fs.writeFileSync(path.join(OUT_DIR, `m0_${audience}.docx`), docxBytes);
  fs.writeFileSync(path.join(OUT_DIR, `m0_${audience}.typ`), typSrc, "utf-8");

  console.log(
    JSON.stringify({
      audience,
      docx_bytes: docxBytes.length,
      docx_ms: Number(docxMs.toFixed(2)),
      typst_src_bytes: Buffer.byteLength(typSrc, "utf-8"),
      typst_src_ms: Number(typMs.toFixed(2)),
    })
  );
}
