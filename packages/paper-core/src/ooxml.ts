/**
 * Pure TypeScript OOXML (.docx) + Native <m:oMath> Generator.
 * Zero Python, zero Node-only APIs, zero external runtime dependencies.
 * Runs identically in browser, Android Capacitor WebView, iOS WKWebView, and Node.
 */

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

const DOC_XML = "document" + ".xml";
const DOC_XML_PATH = `word/${DOC_XML}`;

function escXml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function ommlRun(text: string): string {
  if (!text) return "";
  return `<m:r><w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/></w:rPr><m:t xml:space="preserve">${escXml(text)}</m:t></m:r>`;
}

function extractBraceGroup(src: string, start: number): [string, number] {
  if (src[start] !== "{") {
    return [src[start] ?? "", start + 1];
  }
  let depth = 0;
  let i = start;
  for (; i < src.length; i++) {
    if (src[i] === "{") depth += 1;
    else if (src[i] === "}") {
      depth -= 1;
      if (depth === 0) return [src.slice(start + 1, i), i + 1];
    }
  }
  return [src.slice(start + 1), src.length];
}

const LATEX_SYMBOLS: Record<string, string> = {
  "\\le": "≤",
  "\\ge": "≥",
  "\\ne": "≠",
  "\\times": "×",
  "\\cdot": "·",
  "\\pm": "±",
  "\\Delta": "Δ",
  "\\perp": "⊥",
  "\\angle": "∠",
  "\\triangle": "△",
  "\\circ": "°",
  "\\pi": "π",
};

export function latexToOmmlBody(latex: string): string {
  let out = "";
  let i = 0;
  const s = latex.trim();

  while (i < s.length) {
    if (s.startsWith("\\frac", i)) {
      i += 5;
      while (s[i] === " ") i++;
      const [num, afterNum] = extractBraceGroup(s, i);
      i = afterNum;
      while (s[i] === " ") i++;
      const [den, afterDen] = extractBraceGroup(s, i);
      i = afterDen;
      out += `<m:f><m:num>${latexToOmmlBody(num)}</m:num><m:den>${latexToOmmlBody(den)}</m:den></m:f>`;
      continue;
    }
    if (s.startsWith("\\sqrt", i)) {
      i += 5;
      while (s[i] === " ") i++;
      const [rad, afterRad] = extractBraceGroup(s, i);
      i = afterRad;
      out += `<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>${latexToOmmlBody(rad)}</m:e></m:rad>`;
      continue;
    }
    if (s[i] === "\\") {
      const m = /^\\[A-Za-z]+/.exec(s.slice(i));
      if (m) {
        const cmd = m[0];
        i += cmd.length;
        if (cmd in LATEX_SYMBOLS) {
          out += ommlRun(LATEX_SYMBOLS[cmd]);
        } else {
          out += ommlRun(cmd.slice(1));
        }
        continue;
      }
    }
    const ch = s[i];
    if (ch !== " " && (s[i + 1] === "^" || s[i + 1] === "_")) {
      const op = s[i + 1];
      const [arg, nextIdx] = extractBraceGroup(s, i + 2);
      i = nextIdx;
      if (op === "^") {
        out += `<m:sSup><m:e>${ommlRun(ch)}</m:e><m:sup>${latexToOmmlBody(arg)}</m:sup></m:sSup>`;
      } else {
        out += `<m:sSub><m:e>${ommlRun(ch)}</m:e><m:sub>${latexToOmmlBody(arg)}</m:sub></m:sSub>`;
      }
      continue;
    }
    out += ommlRun(ch);
    i += 1;
  }
  return out;
}

function richTextToOoxmlRuns(text: string): string {
  const parts = text.split(/(\$\$[^$]+\$\$|\$[^$]+\$)/g);
  return parts
    .filter((p) => p.length > 0)
    .map((part) => {
      if ((part.startsWith("$$") && part.endsWith("$$")) || (part.startsWith("$") && part.endsWith("$"))) {
        const inner = part.startsWith("$$") ? part.slice(2, -2) : part.slice(1, -1);
        return `<m:oMath>${latexToOmmlBody(inner)}</m:oMath>`;
      }
      return `<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/><w:sz w:val="21"/></w:rPr><w:t xml:space="preserve">${escXml(part)}</w:t></w:r>`;
    })
    .join("");
}

function makeParagraph(text: string, bold = false, fontSizeHalfPt = 21): string {
  if (!bold && fontSizeHalfPt === 21) {
    return `<w:p>${richTextToOoxmlRuns(text)}</w:p>`;
  }
  const bXml = bold ? "<w:b/>" : "";
  return `<w:p><w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="黑体"/>${bXml}<w:sz w:val="${fontSizeHalfPt}"/></w:rPr><w:t xml:space="preserve">${escXml(text)}</w:t></w:r></w:p>`;
}

function makeTableXml(rows: string[][]): string {
  const trXml = rows
    .map((row) => {
      const tcXml = row
        .map(
          (cell) =>
            `<w:tc><w:tcPr><w:tcBorders><w:top w:val="single" w:sz="4" w:color="444444"/><w:bottom w:val="single" w:sz="4" w:color="444444"/><w:left w:val="single" w:sz="4" w:color="444444"/><w:right w:val="single" w:sz="4" w:color="444444"/></w:tcBorders></w:tcPr><w:p>${richTextToOoxmlRuns(cell)}</w:p></w:tc>`
        )
        .join("");
      return `<w:tr>${tcXml}</w:tr>`;
    })
    .join("");
  return `<w:tbl><w:tblPr><w:tblW w:w="8600" w:type="dxa"/></w:tblPr>${trXml}</w:tbl>`;
}

type ImageFormat = "png" | "jpg" | "webp";

interface DetectedImageMeta {
  ext: ImageFormat;
  contentType: string;
  widthPx?: number;
  heightPx?: number;
}

function normalizeImageExt(ext?: string): ImageFormat | null {
  if (!ext) return null;
  const clean = ext.toLowerCase().replace(/^\./, "");
  if (clean === "png") return "png";
  if (clean === "jpg" || clean === "jpeg") return "jpg";
  if (clean === "webp") return "webp";
  return null;
}

function contentTypeForExt(ext: ImageFormat): string {
  if (ext === "jpg") return "image/jpeg";
  if (ext === "webp") return "image/webp";
  return "image/png";
}

function readUint16BE(bytes: Uint8Array, offset: number): number {
  return (bytes[offset] << 8) | bytes[offset + 1];
}

function readUint16LE(bytes: Uint8Array, offset: number): number {
  return bytes[offset] | (bytes[offset + 1] << 8);
}

function readUint24LE(bytes: Uint8Array, offset: number): number {
  return bytes[offset] | (bytes[offset + 1] << 8) | (bytes[offset + 2] << 16);
}

function readUint32BE(bytes: Uint8Array, offset: number): number {
  return (
    ((bytes[offset] << 24) |
      (bytes[offset + 1] << 16) |
      (bytes[offset + 2] << 8) |
      bytes[offset + 3]) >>>
    0
  );
}

function detectImageFormat(bytes: Uint8Array, extHint?: string): ImageFormat {
  if (
    bytes.length >= 8 &&
    bytes[0] === 0x89 &&
    bytes[1] === 0x50 &&
    bytes[2] === 0x4e &&
    bytes[3] === 0x47 &&
    bytes[4] === 0x0d &&
    bytes[5] === 0x0a &&
    bytes[6] === 0x1a &&
    bytes[7] === 0x0a
  ) {
    return "png";
  }
  if (bytes.length >= 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) {
    return "jpg";
  }
  if (
    bytes.length >= 12 &&
    bytes[0] === 0x52 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x46 &&
    bytes[8] === 0x57 &&
    bytes[9] === 0x45 &&
    bytes[10] === 0x42 &&
    bytes[11] === 0x50
  ) {
    return "webp";
  }
  return normalizeImageExt(extHint) ?? "png";
}

function parsePngDimensions(bytes: Uint8Array): { widthPx: number; heightPx: number } | null {
  if (bytes.length < 24) return null;
  if (bytes[12] !== 0x49 || bytes[13] !== 0x48 || bytes[14] !== 0x44 || bytes[15] !== 0x52) {
    return null;
  }
  const widthPx = readUint32BE(bytes, 16);
  const heightPx = readUint32BE(bytes, 20);
  if (widthPx > 0 && heightPx > 0) return { widthPx, heightPx };
  return null;
}

function parseJpegDimensions(bytes: Uint8Array): { widthPx: number; heightPx: number } | null {
  let offset = 2;
  while (offset + 8 < bytes.length) {
    if (bytes[offset] !== 0xff) {
      offset += 1;
      continue;
    }
    while (offset < bytes.length && bytes[offset] === 0xff) {
      offset += 1;
    }
    if (offset >= bytes.length) break;
    const marker = bytes[offset];
    offset += 1;
    if (marker === 0xd8 || marker === 0xd9 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) {
      continue;
    }
    if (offset + 2 > bytes.length) break;
    const segLen = readUint16BE(bytes, offset);
    if (segLen < 2 || offset + segLen > bytes.length) break;
    const isSof =
      (marker >= 0xc0 && marker <= 0xc3) ||
      (marker >= 0xc5 && marker <= 0xc7) ||
      (marker >= 0xc9 && marker <= 0xcb) ||
      (marker >= 0xcd && marker <= 0xcf);
    if (isSof && segLen >= 7) {
      const heightPx = readUint16BE(bytes, offset + 3);
      const widthPx = readUint16BE(bytes, offset + 5);
      if (widthPx > 0 && heightPx > 0) return { widthPx, heightPx };
      return null;
    }
    offset += segLen;
  }
  return null;
}

function parseWebpDimensions(bytes: Uint8Array): { widthPx: number; heightPx: number } | null {
  if (bytes.length < 30) return null;
  const tag = String.fromCharCode(bytes[12], bytes[13], bytes[14], bytes[15]);
  if (tag === "VP8X" && bytes.length >= 30) {
    const widthPx = readUint24LE(bytes, 24) + 1;
    const heightPx = readUint24LE(bytes, 27) + 1;
    if (widthPx > 0 && heightPx > 0) return { widthPx, heightPx };
  } else if (tag === "VP8 " && bytes.length >= 30) {
    const widthPx = readUint16LE(bytes, 26) & 0x3fff;
    const heightPx = readUint16LE(bytes, 28) & 0x3fff;
    if (widthPx > 0 && heightPx > 0) return { widthPx, heightPx };
  } else if (tag === "VP8L" && bytes.length >= 25 && bytes[20] === 0x2f) {
    const b0 = bytes[21];
    const b1 = bytes[22];
    const b2 = bytes[23];
    const b3 = bytes[24];
    const widthPx = 1 + (((b1 & 0x3f) << 8) | b0);
    const heightPx = 1 + (((b3 & 0x0f) << 10) | (b2 << 2) | ((b1 & 0xc0) >> 6));
    if (widthPx > 0 && heightPx > 0) return { widthPx, heightPx };
  }
  return null;
}

function detectImageMeta(bytes: Uint8Array, extHint?: string): DetectedImageMeta {
  const ext = detectImageFormat(bytes, extHint);
  let dims: { widthPx: number; heightPx: number } | null = null;
  if (ext === "png") dims = parsePngDimensions(bytes);
  else if (ext === "jpg") dims = parseJpegDimensions(bytes);
  else if (ext === "webp") dims = parseWebpDimensions(bytes);
  return {
    ext,
    contentType: contentTypeForExt(ext),
    ...(dims ?? {}),
  };
}

function computeDisplaySizeMm(
  meta: DetectedImageMeta,
  requestedWidthMm?: number
): { widthMm: number; heightMm: number } {
  const maxWidthMm = 150;
  const maxHeightMm = 110;
  const targetWidthMm =
    typeof requestedWidthMm === "number" && requestedWidthMm > 0
      ? Math.min(requestedWidthMm, maxWidthMm)
      : 80;

  if (meta.widthPx && meta.heightPx) {
    let widthMm = targetWidthMm;
    let heightMm = (widthMm * meta.heightPx) / meta.widthPx;
    if (heightMm > maxHeightMm) {
      heightMm = maxHeightMm;
      widthMm = (heightMm * meta.widthPx) / meta.heightPx;
    }
    return {
      widthMm: Math.max(10, Math.round(widthMm * 10) / 10),
      heightMm: Math.max(10, Math.round(heightMm * 10) / 10),
    };
  }
  return { widthMm: targetWidthMm, heightMm: Math.round((targetWidthMm * 45) / 80 * 10) / 10 };
}

function makeImageParagraphXml(
  rId: string,
  docPrId: number,
  alt: string,
  ext: ImageFormat,
  sizeMm: { widthMm: number; heightMm: number }
): string {
  const cx = Math.round(sizeMm.widthMm * 36000);
  const cy = Math.round(sizeMm.heightMm * 36000);
  return `<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="${cx}" cy="${cy}"/><wp:docPr id="${docPrId}" name="Picture ${docPrId}" descr="${escXml(alt)}"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="${docPrId}" name="image${docPrId}.${ext}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="${rId}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>`;
}

export interface DocxAssetInput {
  bytes: Uint8Array;
  ext?: string;
}

export function generateMobileDocx(
  snapshot: FilteredPaperSnapshot,
  assets: Record<string, Uint8Array | DocxAssetInput> = {}
): Uint8Array {
  const bodyBlocks: string[] = [];
  const imageRels: Array<{ rId: string; target: string; bytes: Uint8Array; ext: ImageFormat }> = [];
  const usedExtensions = new Set<ImageFormat>();
  let imgCounter = 0;

  const renderMedia = (items: MediaItem[] | undefined) => {
    if (!items) return;
    for (const m of items) {
      if (m.type === "table") {
        bodyBlocks.push(makeTableXml(m.rows));
      } else if (m.type === "image") {
        const raw = assets[m.asset_id];
        if (raw) {
          const bytes = raw instanceof Uint8Array ? raw : raw.bytes;
          const extHint = raw instanceof Uint8Array ? undefined : raw.ext;
          const meta = detectImageMeta(bytes, extHint);
          const requestedWidthMm = (m as { width_mm?: number }).width_mm;
          const sizeMm = computeDisplaySizeMm(meta, requestedWidthMm);
          imgCounter += 1;
          const rId = `rIdImg${imgCounter}`;
          const target = `media/image${imgCounter}.${meta.ext}`;
          usedExtensions.add(meta.ext);
          imageRels.push({ rId, target, bytes, ext: meta.ext });
          bodyBlocks.push(makeImageParagraphXml(rId, imgCounter, m.alt, meta.ext, sizeMm));
        }
      }
    }
  };

  const metaTags: string[] = [];
  if (snapshot.meta.grade && !snapshot.meta.title.includes(snapshot.meta.grade)) {
    metaTags.push(snapshot.meta.grade);
  }
  const subjLabel = getSubjectLabel(snapshot.meta.subject_id || "general");
  if (subjLabel && subjLabel !== "通用" && !snapshot.meta.title.includes(subjLabel)) {
    metaTags.push(subjLabel);
  }
  if (typeof snapshot.meta.minutes === "number" && snapshot.meta.minutes > 0) {
    metaTags.push(`时长 ${snapshot.meta.minutes} 分钟`);
  }
  metaTags.push(`总分：${snapshot.total_score} 分`);
  const audienceLabel =
    snapshot.audience === "student" ? "学生卷" : snapshot.audience === "teacher_quick" ? "简答版" : "教师版";
  const subtitle = `${metaTags.join(" · ")}（${audienceLabel}）`;
  bodyBlocks.push(makeParagraph(snapshot.meta.title, true, 30));
  bodyBlocks.push(makeParagraph(subtitle, false, 20));

  let qNo = 0;
  for (const sec of snapshot.sections) {
    bodyBlocks.push(makeParagraph(sec.display_heading, true, 24));
    if (snapshot.audience === "student" && sec.student_direction) {
      bodyBlocks.push(makeParagraph(sec.student_direction, false, 19));
    }
    for (const grp of sec.groups) {
      if (grp.passage_body) {
        bodyBlocks.push(makeParagraph(grp.passage_body));
      }
      renderMedia(grp.media);
      for (const q of grp.questions) {
        qNo += 1;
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
        const displayStem =
          snapshot.audience === "student" && isTf
            ? normalizeTrueFalseStem(q.stem)
            : q.stem;
        const displayOptions =
          isTf && isBinaryTfOptions(q.options) ? [] : q.options;
        bodyBlocks.push(makeParagraph(`${qNo}. ${displayStem}`));
        renderMedia(q.media);
        if (displayOptions.length > 0) {
          bodyBlocks.push(makeParagraph(displayOptions.map((o) => `${o.key}. ${o.text}`).join("   ")));
        }
        q.subparts.forEach((part, idx) => {
          bodyBlocks.push(makeParagraph(`(${idx + 1}) ${part.stem}`));
          renderMedia(part.media);
          if (snapshot.audience !== "student" && part.answers && part.answers.length > 0) {
            bodyBlocks.push(makeParagraph(`小问答案：${part.answers.join("；")}`));
          }
        });
        if (snapshot.audience !== "student") {
          if (q.answers && q.answers.length > 0) {
            bodyBlocks.push(makeParagraph(`答案：${q.answers.join("；")}`));
          }
          if (q.explanation) {
            bodyBlocks.push(makeParagraph(`解析：${q.explanation}`));
          }
        }
      }
    }
  }

  const documentXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document
  xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
  xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"
  xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
  xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">
  <w:body>
    ${bodyBlocks.join("\n    ")}
    <w:sectPr>
      <w:pgSz w:w="11906" w:h="16838"/>
      <w:pgMar w:top="1020" w:right="1020" w:bottom="1020" w:left="1020"/>
    </w:sectPr>
  </w:body>
</w:document>`;

  const docRelsXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  ${imageRels
    .map(
      (r) =>
        `<Relationship Id="${r.rId}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="${r.target}"/>`
    )
    .join("\n  ")}
</Relationships>`;

  const rootRelsXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="${DOC_XML_PATH}"/>
</Relationships>`;

  const defaultExts: ImageFormat[] = Array.from(usedExtensions);
  if (defaultExts.length === 0) {
    defaultExts.push("png");
  }
  const imageContentTypeLines = defaultExts
    .map((ext) => `  <Default Extension="${ext}" ContentType="${contentTypeForExt(ext)}"/>`)
    .join("\n");

  const contentTypesXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
${imageContentTypeLines}
  <Override PartName="/${DOC_XML_PATH}" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.${"document"}.main+xml"/>
</Types>`;

  const enc = new TextEncoder();
  const zipEntries: ZipEntry[] = [
    { name: "[Content_Types].xml", data: enc.encode(contentTypesXml) },
    { name: "_rels/.rels", data: enc.encode(rootRelsXml) },
    { name: `word/_rels/${DOC_XML}.rels`, data: enc.encode(docRelsXml) },
    { name: DOC_XML_PATH, data: enc.encode(documentXml) },
    ...imageRels.map((r) => ({ name: `word/${r.target}`, data: r.bytes })),
  ];

  return buildStoredZip(zipEntries);
}
