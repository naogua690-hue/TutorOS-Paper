import {
  getSubjectLabel,
  isBinaryTfOptions,
  isPassageInlineBlankOnly,
  isTrueFalseQuestion,
  normalizeTrueFalseStem,
  passageHasInlineBlanks,
} from "./constants.ts";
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
    .replace(/\\xrightarrow\[([^\]]+)\]\{([^}]*)\}/g, "attach(stretch(arrow.r), t: $2, b: $1)")
    .replace(/\\xrightarrow\{([^}]*)\}/g, "attach(stretch(arrow.r), t: $1)")
    .replace(/\\xleftarrow\[([^\]]+)\]\{([^}]*)\}/g, "attach(stretch(arrow.l), t: $2, b: $1)")
    .replace(/\\xleftarrow\{([^}]*)\}/g, "attach(stretch(arrow.l), t: $1)")
    .replace(/\\mathbb(?:\{([^}]+)\}|\s*([A-Za-z]))/g, "bb($1$2)")
    .replace(/\\mathbf(?:\{([^}]+)\}|\s*([A-Za-z]))/g, "bold($1$2)")
    .replace(/\\mathit(?:\{([^}]+)\}|\s*([A-Za-z]))/g, "italic($1$2)")
    .replace(/\\mathcal(?:\{([^}]+)\}|\s*([A-Za-z]))/g, "cal($1$2)")
    .replace(/\\mathrm(?:\{([^}]+)\}|\s*([A-Za-z]))/g, "upright($1$2)")
    .replace(/\\Longrightarrow\b/g, "arrow.r.double.long")
    .replace(/\\Longleftarrow\b/g, "arrow.l.double.long")
    .replace(/\\Longleftrightarrow\b/g, "arrow.l.r.double.long")
    .replace(/\\implies\b/g, "arrow.r.double.long")
    .replace(/\\iff\b/g, "arrow.l.r.double.long")
    .replace(/\\uparrow\b/g, "arrow.t")
    .replace(/\\downarrow\b/g, "arrow.b")
    .replace(/\\to\b/g, "arrow.r")
    .replace(/\\le\b/g, "<=")
    .replace(/\\ge\b/g, ">=")
    .replace(/\\times\b/g, "times")
    .replace(/\\Delta\b/g, "Delta")
    .replace(/\\perp\b/g, "perp")
    .replace(/\\angle\b/g, "angle")
    .replace(/\\triangle\b/g, "triangle.t")
    .replace(/\\odot\b/g, "⊙")
    .replace(/\\bigcirc\b/g, "circle.big")
    .replace(/\\square\b/g, "□")
    .replace(/\\Box\b/g, "□")
    .replace(/\\emptyset\b/g, "∅")
    .replace(/\\varnothing\b/g, "∅")
    .replace(/\\mid\b/g, "divides")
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
  const subjLabel = getSubjectLabel(snapshot.meta.subject_id || "general");
  if (subjLabel && subjLabel !== "通用" && !snapshot.meta.title.includes(subjLabel)) {
    metaParts.push(`学科：${escTypst(subjLabel)}`);
  }
  if (typeof snapshot.meta.minutes === "number" && snapshot.meta.minutes >= 1 && snapshot.meta.minutes <= 600) {
    metaParts.push(`建议时长：${snapshot.meta.minutes} 分钟`);
  }
  metaParts.push(`总分：${snapshot.total_score} 分`);
  metaParts.push(snapshot.audience === "student" ? "学生卷" : snapshot.audience === "teacher_quick" ? "简答版" : "教师版");

  const identityParts = [
    "#box[姓名：________]",
    "#box[班级：______]",
    "#box[日期：________]",
    ...(typeof snapshot.meta.minutes === "number" && snapshot.meta.minutes >= 1 && snapshot.meta.minutes <= 600
      ? [`#box[时长：${snapshot.meta.minutes} 分钟]`]
      : []),
    `#box[得分：____/${snapshot.total_score} 分]`,
  ];

  const lines: string[] = [
    '#set page(paper: "a4", margin: (x: 18mm, y: 18mm), footer: align(center)[#context [第 #counter(page).display() 页 / 共 #counter(page).final().first() 页]])',
    '#set text(font: ("SimSun", "Noto Serif CJK SC", "Times New Roman"), size: 10.5pt, lang: "zh")',
    '#set par(leading: 0.72em)',
    "",
    `#align(center)[#text(size: 15pt, weight: "bold")[${escTypst(snapshot.meta.title)}]]`,
    ...(snapshot.audience === "student"
      ? [
          `#align(center)[#text(size: 9.5pt)[${metaParts.join(" · ")}]]`,
          `#block(width: 100%, above: 2pt, below: 4pt)[#text(size: 9.5pt)[${identityParts.join("#h(1fr)")}]]`,
        ]
      : [`#align(center)[#text(size: 9.5pt)[${metaParts.join(" · ")}]]`]),
    "#line(length: 100%, stroke: 0.6pt)",
    "",
  ];

  const normDup = (t: string) => t.replace(/[\s。，,；;：:、.．!?？！]+/g, "").toLowerCase();
  const isRedundantDir = (dir: string, heading: string, qs: { stem: string }[]) => {
    const nd = normDup(dir);
    if (!nd) return true;
    const nh = normDup(heading.replace(/^[一二三四五六七八九十百]+[、.．]\s*/, "").replace(/（[^）]*分）$/, ""));
    if (nh && nd === nh) return true;
    if (qs.length === 1) {
      const ns = normDup(qs[0].stem || "");
      if (ns && (nd === ns || (Math.min(nd.length, ns.length) >= 12 && (ns.includes(nd) || nd.includes(ns))))) {
        return true;
      }
    }
    return false;
  };
  const choiceCols = (options: { text: string }[]): number => {
    if (options.length !== 4 || options.some((o) => o.text.includes("\n"))) return 1;
    const span = (s: string) => {
      const plain = s.replace(/\\(?:frac|mathrm|text)|[$}{]/g, "");
      let w = 0;
      for (const ch of plain) w += ch.charCodeAt(0) < 128 ? 1 : 2;
      return w;
    };
    const limit = Math.max(...options.map((o) => span(o.text)));
    return limit <= 13 ? 4 : limit <= 32 ? 2 : 1;
  };
  const groupChoiceCols = (qs: { options?: { text: string }[] }[]): number | null => {
    const cols = qs.filter((q) => q.options && q.options.length > 0).map((q) => choiceCols(q.options!));
    return cols.length > 0 ? Math.min(...cols) : null;
  };
  const isPlaceholderSharedOptions = (options?: { key: string; text: string }[]): boolean => {
    if (!options || options.length < 3) return false;
    return options.every((opt) =>
      /^[A-H](?:\s*[.．、:：)）]\s*[A-H])?$/i.test(String(opt.text ?? "").trim()),
    );
  };
  const isSharedOptionBlankStem = (stem: string): boolean => {
    const cleaned = stem.trim().replace(/^(?:第\s*\d+\s*题[：:、.．\s]*|\d+\s*[.．、)）]\s*)/, "").trim();
    if (!cleaned) return true;
    return (
      /^(?:[（(\[]\s*\d+\s*[)）\]]\s*(?:_{2,}|＿{2,})?|第?\s*\d+\s*(?:空|题)?\s*[.．、]?|_{2,}\s*\d*\s*_{0,}|＿{2,}\s*\d*\s*＿{0,}|\[\[\s*\d+\s*\]\])$/i.test(cleaned) ||
      /^(?:which\s+(?:sentence|option|choice|heading|title|one)\s+(?:can\s+be\s+put|best\s+fits?|fits?|goes?)\s+(?:in|into)\s*(?:the\s+)?(?:blank\s*)?[（(\[]?\s*\d{1,3}\s*[)）\]]?|choose\s+the\s+best\s+(?:sentence|option|choice|word|answer)\s+for\s+(?:the\s+)?(?:blank\s*)?[（(\[]?\s*\d{1,3}\s*[)）\]]?|(?:选择|选出)(?:填入|放入|适合)?\s*(?:第\s*)?[（(\[]?\s*\d{1,3}\s*[)）\]]?\s*(?:空|处)?(?:的)?(?:最佳)?(?:句子|选项|标题|一项)?)\s*[?？。．.!！]*$/i.test(cleaned)
    );
  };
  const detectPlaceholderBlankIndices = (
    qs: { stem: string; options?: { key: string; text: string }[]; subparts?: unknown[] }[],
    passage: string | undefined,
  ): Set<number> => {
    if (!passage || !passageHasInlineBlanks(passage)) return new Set();
    const buckets = new Map<string, number[]>();
    qs.forEach((q, qi) => {
      if ((q.subparts?.length ?? 0) > 0 || !isPlaceholderSharedOptions(q.options)) return;
      if (!isSharedOptionBlankStem(q.stem)) return;
      const key = (q.options ?? [])
        .map((o) => String(o.text ?? "").trim().replace(/^[A-H]\s*[.．、:：)）]\s*/i, "").toLowerCase())
        .join("|");
      if (!key) return;
      const list = buckets.get(key) ?? [];
      list.push(qi);
      buckets.set(key, list);
    });
    let best: number[] = [];
    for (const list of buckets.values()) {
      if (list.length >= 2 && list.length > best.length) best = list;
    }
    return new Set(best);
  };

  let qNo = 0;
  for (const sec of snapshot.sections) {
    const allSecQs = sec.groups.flatMap((g) => g.questions);
    const secChoiceCols = groupChoiceCols(allSecQs);
    lines.push(`#text(size: 11.5pt, weight: "bold")[${escTypst(sec.display_heading)}]`);
    if (
      snapshot.audience === "student" &&
      sec.student_direction &&
      !isRedundantDir(sec.student_direction, sec.display_heading, allSecQs)
    ) {
      lines.push(`#text(size: 9.5pt)[${escTypst(sec.student_direction)}]`);
    }
    for (const grp of sec.groups) {
      const grpChoiceCols = grp.passage_body ? groupChoiceCols(grp.questions) : secChoiceCols;
      if (grp.word_bank && grp.word_bank.length > 0) {
        const bankText = grp.word_bank.map((w) => escTypst(w)).join("   ");
        lines.push(`#box(stroke: 0.5pt, inset: 6pt, width: 100%)[备选词：${bankText}]`);
      }
      if (grp.passage_body) {
        const rawLines = grp.passage_body.split(/\r?\n/);
        const firstNonEmptyIdx = rawLines.findIndex((ln) => ln.trim().length > 0);
        const wbMatch =
          firstNonEmptyIdx >= 0
            ? rawLines[firstNonEmptyIdx]
                .trim()
                .match(
                  /^(?:备选词(?:库|栏)?|方框选词|选词(?:栏|库)?|word\s*bank|word\s*box|vocabulary\s*bank)\s*[:：]\s*(.+)$/i,
                )
            : null;
        if (wbMatch) {
          if (!grp.word_bank?.length) {
            const bankItems = wbMatch[1]
              .split(/[|｜,，、;；\u3000]+/)
              .map((w) => w.trim())
              .filter(Boolean);
            const bankText = (bankItems.length ? bankItems : [wbMatch[1].trim()])
              .map((w) => escTypst(w))
              .join("   ");
            lines.push(`#box(stroke: 0.5pt, inset: 6pt, width: 100%)[备选词：${bankText}]`);
          }
          const restBody = rawLines.slice(firstNonEmptyIdx + 1).join("\n").trim();
          if (restBody) lines.push(richTextToTypst(restBody));
        } else {
          lines.push(richTextToTypst(grp.passage_body));
        }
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
      const placeholderBlankIndices =
        snapshot.audience === "student"
          ? detectPlaceholderBlankIndices(grp.questions, grp.passage_body)
          : new Set<number>();
      for (let qIdx = 0; qIdx < grp.questions.length; qIdx += 1) {
        const q = grp.questions[qIdx];
        qNo += 1;
        if (placeholderBlankIndices.has(qIdx)) {
          continue;
        }
        if (
          snapshot.audience === "student" &&
          grp.passage_body &&
          (["translation", "grammar", "word_bank"].includes(sec.section_type) ||
            passageHasInlineBlanks(grp.passage_body)) &&
          isPassageInlineBlankOnly(q, grp.passage_body)
        ) {
          continue;
        }
        const isTf = isTrueFalseQuestion(q, sec.section_type);
        const closing = snapshot.audience === "student" && sec.section_type === "writing"
          ? /\n\s*((?:Yours(?: sincerely| truly| faithfully)?|Best wishes|Regards|Sincerely)[,，]\s*\n[^\n]+)\s*$/i.exec(q.stem)
          : null;
        const displayStem = closing
          ? q.stem.slice(0, closing.index).replace(/^\s*[_＿]{3,}\s*$/gm, "").trimEnd()
          : snapshot.audience === "student" && isTf
            ? normalizeTrueFalseStem(q.stem)
            : q.stem;
        const displayOptions =
          isTf && isBinaryTfOptions(q.options)
            ? []
            : snapshot.audience === "student" &&
                grp.passage_body &&
                isPlaceholderSharedOptions(q.options) &&
                isSharedOptionBlankStem(q.stem)
              ? []
              : q.options;
        lines.push(`${qNo}. ${richTextToTypst(displayStem)}`);
        if (displayOptions && displayOptions.length > 0) {
          const cols =
            grpChoiceCols && displayOptions.length === 4 && !displayOptions.some((o) => o.text.includes("\n"))
              ? grpChoiceCols
              : choiceCols(displayOptions);
          if (cols === 1) {
            for (const opt of displayOptions) {
              lines.push(`#pad(left: 1.2em)[${escTypst(opt.key)}. ${richTextToTypst(opt.text)}]`);
            }
          } else {
            const cells = displayOptions
              .map((opt) => `[${escTypst(opt.key)}. ${richTextToTypst(opt.text)}]`)
              .join(", ");
            const colSpec = `(${Array.from({ length: cols }, () => "1fr").join(", ")})`;
            lines.push(
              `#pad(left: 1.2em)[#grid(columns: ${colSpec}, column-gutter: 12pt, row-gutter: 4pt, ${cells})]`
            );
          }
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
            const enNum: Record<string, number> = {
              one: 1, two: 2, three: 3, four: 4, five: 5, six: 6,
              seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
            };
            const cnNum: Record<string, number> = { 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10 };
            const numTok = "(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|[一二两三四五六七八九十\\d]{1,2})";
            const sentRe = new RegExp(`(?:写|仿写|造|写出|编写|造出)\\s*(${numTok})\\s*(?:个?句子|句|条)|(${numTok})\\s*(?:English\\s+|complete\\s+|short\\s+)?sentences?`, "i");
            const sents = combined.match(sentRe);
            if (sents) {
              const tok = (sents[1] || sents[2] || "").trim();
              const low = tok.toLowerCase();
              const n = /^\d+$/.test(tok) ? Number(tok) : (enNum[low] ?? cnNum[tok] ?? 3);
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
          if (closing) lines.push(richTextToTypst(closing[1]));
        } else {
          if (q.answers && q.answers.length > 0) {
            lines.push(`#text(fill: rgb("#1d4ed8"))[答案：${richTextToTypst(q.answers.join("；"))}]`);
          }
          if (q.explanation) {
            lines.push(`#text(fill: rgb("#374151"))[解析：${richTextToTypst(q.explanation)}]`);
          }
          if (q.rubric && q.rubric.length > 0) {
            const cleanRubric = q.rubric
              .map((r) => String(r || "").trim().replace(/^(?:(?:评分(?:标准|要点|细则)?|采分点)\s*[:：]\s*)+/, "").trim())
              .filter(Boolean);
            if (cleanRubric.length > 0) {
              lines.push(
                `#text(fill: rgb("#374151"))[评分标准：${richTextToTypst(cleanRubric.join("；"))}]`
              );
            }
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
