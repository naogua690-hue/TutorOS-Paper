import type { FilteredPaperSnapshot, MediaItem } from "./types.ts";
import { buildStoredZip, type ZipEntry } from "./zip.ts";

export interface TypstAssetInput {
  bytes: Uint8Array;
  ext?: string;
}

export interface TypstPackageResult {
  filename: string;
  mimeType: string;
  bytes: Uint8Array;
  isZip: boolean;
  typSource: string;
  assetCount: number;
  missingAssetIds: string[];
}

export function collectSnapshotAssetIds(snapshot: FilteredPaperSnapshot): string[] {
  const ids = new Set<string>();
  const scan = (items: MediaItem[] | undefined) => {
    if (!items) return;
    for (const m of items) {
      if (m.type === "image" && m.asset_id) {
        ids.add(m.asset_id);
      }
    }
  };
  for (const sec of snapshot.sections) {
    for (const grp of sec.groups) {
      scan(grp.media);
      for (const q of grp.questions) {
        scan(q.media);
        for (const sp of q.subparts ?? []) {
          scan(sp.media);
        }
      }
    }
  }
  return Array.from(ids);
}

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
    ...(snapshot.audience === "student"
      ? [
          `#align(center)[#text(size: 9.5pt)[${metaParts.join(" · ")}]]`,
          `#block(width: 100%, above: 2pt, below: 4pt)[#text(size: 9.5pt)[#box[姓名：________]#h(1fr)#box[班级：______]#h(1fr)#box[日期：________]#h(1fr)#box[得分：____/${snapshot.total_score} 分]]]`,
        ]
      : [`#align(center)[#text(size: 9.5pt)[${metaParts.join(" · ")}]]`]),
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
          for (const m of part.media ?? []) {
            if (m.type === "image" && imagePathByAssetId[m.asset_id]) {
              lines.push(`  #align(center)[#image("${imagePathByAssetId[m.asset_id]}", width: 64mm)]`);
            }
          }
          if (snapshot.audience !== "student" && part.answers && part.answers.length > 0) {
            lines.push(
              `  #text(fill: rgb("#1d4ed8"))[小问答案：${richTextToTypst(part.answers.join("；"))}]`
            );
          }
        });
        if (snapshot.audience === "student") {
          const inferWritingLines = () => {
            const combined = `${sec.display_heading}\n${sec.student_direction ?? ""}\n${q.stem}`;
            const words = combined.match(/(\d{1,4})\s*(?:个?单词|词|words?|字)/i);
            if (words) {
              const limit = Math.min(1200, Number(words[1]));
              if (limit >= 80) return Math.min(16, Math.max(10, Math.ceil(limit / 9) + 2));
              if (limit >= 40) return Math.min(10, Math.max(6, Math.ceil(limit / 10) + 2));
              return Math.max(3, Math.ceil(limit / 10) + 1);
            }
            const sents = combined.match(/(?:写|仿写|造)\s*([一二两三四五六七八九十\d]{1,2})\s*(?:个?句子|句)/);
            if (sents) {
              const map: Record<string, number> = { 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10 };
              const n = /^\d+$/.test(sents[1]) ? Number(sents[1]) : (map[sents[1]] ?? 3);
              return Math.max(2, Math.min(10, n + (n <= 5 ? 1 : 2)));
            }
            if (/写一段话|短段|小段|a\s+(?:short\s+)?paragraph/i.test(combined)) return 5;
            return 8;
          };
          const defaultLines =
            sec.section_type === "solution" ? 4 : sec.section_type === "writing" ? inferWritingLines() : 0;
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

function normalizeTypFilename(filename: string): string {
  const cleaned = filename.replace(/[\\/:*?"<>|]/g, "_").trim() || "paper";
  if (cleaned.toLowerCase().endsWith(".typ.zip")) {
    return cleaned.slice(0, -4);
  }
  if (cleaned.toLowerCase().endsWith(".typ")) {
    return cleaned;
  }
  return `${cleaned}.typ`;
}

export function buildTypstPackage(
  snapshot: FilteredPaperSnapshot,
  filename: string,
  assets: Record<string, TypstAssetInput | Uint8Array> = {}
): TypstPackageResult {
  const typFilename = normalizeTypFilename(filename);
  const ids = collectSnapshotAssetIds(snapshot);
  const imagePathByAssetId: Record<string, string> = {};
  const assetEntries: ZipEntry[] = [];
  const missingAssetIds: string[] = [];

  for (const id of ids) {
    const raw = assets[id];
    if (!raw) {
      missingAssetIds.push(id);
      continue;
    }
    const bytes = raw instanceof Uint8Array ? raw : raw.bytes;
    const ext = (raw instanceof Uint8Array ? "png" : raw.ext || "png")
      .toLowerCase()
      .replace(/^\./, "") || "png";
    const relPath = `assets/${id}.${ext}`;
    imagePathByAssetId[id] = relPath;
    assetEntries.push({ name: relPath, data: bytes });
  }

  const typSource = snapshotToTypstSource(snapshot, imagePathByAssetId);
  const typBytes = new TextEncoder().encode(typSource);

  if (assetEntries.length > 0) {
    const zipBytes = buildStoredZip([{ name: typFilename, data: typBytes }, ...assetEntries]);
    return {
      filename: `${typFilename}.zip`,
      mimeType: "application/zip",
      bytes: zipBytes,
      isZip: true,
      typSource,
      assetCount: assetEntries.length,
      missingAssetIds,
    };
  }

  return {
    filename: typFilename,
    mimeType: "text/plain;charset=utf-8",
    bytes: typBytes,
    isZip: false,
    typSource,
    assetCount: 0,
    missingAssetIds,
  };
}
