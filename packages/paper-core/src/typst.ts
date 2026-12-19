import type { FilteredPaperSnapshot } from "./types.ts";

function escTypst(text: string): string {
  return text.replace(/([#*_`\\<>@[\]])/g, "\\$1");
}

function latexToTypstMath(latex: string): string {
  return latex
    .replace(/\\frac\{([^}]+)\}\{([^}]+)\}/g, "($1)/($2)")
    .replace(/\\sqrt\{([^}]+)\}/g, "sqrt($1)")
    .replace(/\\le\b/g, "<=")
    .replace(/\\ge\b/g, ">=")
    .replace(/\\times\b/g, "times")
    .replace(/\\Delta\b/g, "Delta")
    .replace(/\\perp\b/g, "perp")
    .replace(/\\angle\b/g, "angle")
    .replace(/\\triangle\b/g, "triangle.t")
    .replace(/\^\\circ/g, "degree")
    .replace(/\b([A-Z]{2,})\b/g, '"$1"');
}

function richTextToTypst(text: string): string {
  const parts = text.split(/(\$\$[^$]+\$\$|\$[^$]+\$)/g);
  return parts
    .filter((p) => p.length > 0)
    .map((part) => {
      if (part.startsWith("$$") && part.endsWith("$$")) {
        return `$ ${latexToTypstMath(part.slice(2, -2))} $`;
      }
      if (part.startsWith("$") && part.endsWith("$")) {
        return `$${latexToTypstMath(part.slice(1, -1))}$`;
      }
      return escTypst(part);
    })
    .join("");
}

export function snapshotToTypstSource(
  snapshot: FilteredPaperSnapshot,
  imagePathByAssetId: Record<string, string> = {}
): string {
  const metaParts: string[] = [];
  if (snapshot.meta.grade) {
    metaParts.push(`年级：${escTypst(snapshot.meta.grade)}`);
  }
  metaParts.push(`总分：${snapshot.total_score} 分`);
  metaParts.push(snapshot.audience === "student" ? "学生卷" : "教师解析版");

  const lines: string[] = [
    '#set page(paper: "a4", margin: (x: 18mm, y: 18mm))',
    '#set text(font: ("SimSun", "Noto Serif CJK SC", "Times New Roman"), size: 10.5pt, lang: "zh")',
    '#set par(leading: 0.72em)',
    "",
    `#align(center)[#text(size: 15pt, weight: "bold")[${escTypst(snapshot.meta.title)}]]`,
    `#align(center)[#text(size: 9.5pt)[${metaParts.join(" · ")}]]`,
    "#line(length: 100%, stroke: 0.6pt)",
    "",
  ];

  let qNo = 0;
  for (const sec of snapshot.sections) {
    lines.push(`#text(size: 11.5pt, weight: "bold")[${escTypst(sec.display_heading)}]`);
    if (snapshot.audience === "student" && sec.student_direction) {
      lines.push(`#text(size: 9.5pt)[${escTypst(sec.student_direction)}]`);
    }
    for (const grp of sec.groups) {
      if (grp.word_bank && grp.word_bank.length > 0) {
        const bankText = grp.word_bank.map((w) => escTypst(w)).join("   ");
        lines.push(`#box(stroke: 0.5pt, inset: 6pt, width: 100%)[备选词：${bankText}]`);
      }
      if (grp.passage_body) {
        lines.push(richTextToTypst(grp.passage_body));
      }
      for (const m of grp.media) {
        if (m.type === "image" && imagePathByAssetId[m.asset_id]) {
          lines.push(`#align(center)[#image("${imagePathByAssetId[m.asset_id]}", width: 72mm)]`);
        } else if (m.type === "table") {
          const cols = m.rows[0]?.length ?? 1;
          const cells = m.rows
            .flat()
            .map((c) => `[${richTextToTypst(c)}]`)
            .join(", ");
          lines.push(`#table(columns: ${cols}, stroke: 0.5pt, ${cells})`);
        }
      }
      for (const q of grp.questions) {
        qNo += 1;
        lines.push(`${qNo}. ${richTextToTypst(q.stem)}`);
        if (q.options && q.options.length > 0) {
          const cells = q.options
            .map((opt) => `[${escTypst(opt.key)}. ${richTextToTypst(opt.text)}]`)
            .join(", ");
          lines.push(
            `#pad(left: 1.2em)[#grid(columns: (1fr, 1fr), column-gutter: 12pt, row-gutter: 4pt, ${cells})]`
          );
        }
        for (const m of q.media) {
          if (m.type === "image" && imagePathByAssetId[m.asset_id]) {
            lines.push(`#align(center)[#image("${imagePathByAssetId[m.asset_id]}", width: 72mm)]`);
          } else if (m.type === "table") {
            const cols = m.rows[0]?.length ?? 1;
            const cells = m.rows
              .flat()
              .map((c) => `[${richTextToTypst(c)}]`)
              .join(", ");
            lines.push(`#table(columns: ${cols}, stroke: 0.5pt, ${cells})`);
          }
        }
        q.subparts.forEach((part, idx) => {
          lines.push(`  (${idx + 1}) ${richTextToTypst(part.stem)}`);
          if (snapshot.audience !== "student" && part.answers && part.answers.length > 0) {
            lines.push(
              `  #text(fill: rgb("#1d4ed8"))[小问答案：${richTextToTypst(part.answers.join("；"))}]`
            );
          }
        });
        if (snapshot.audience === "student") {
          const defaultLines =
            sec.section_type === "solution" ? 4 : sec.section_type === "writing" ? 8 : 0;
          const lineCount =
            typeof q.answer_lines === "number" ? q.answer_lines : defaultLines;
          if (lineCount > 0) {
            lines.push("#v(4pt)");
            for (let li = 0; li < lineCount; li += 1) {
              lines.push("#v(14pt)");
              lines.push('#line(length: 100%, stroke: 0.4pt + gray)');
            }
            lines.push("#v(4pt)");
          }
        } else {
          if (q.answers && q.answers.length > 0) {
            lines.push(`#text(fill: rgb("#1d4ed8"))[答案：${richTextToTypst(q.answers.join("；"))}]`);
          }
          if (q.explanation) {
            lines.push(`#text(fill: rgb("#374151"))[解析：${richTextToTypst(q.explanation)}]`);
          }
          if (q.rubric && q.rubric.length > 0) {
            lines.push(
              `#text(fill: rgb("#374151"))[评分标准：${richTextToTypst(q.rubric.join("；"))}]`
            );
          }
        }
      }
    }
    lines.push("");
  }

  return lines.join("\n");
}
