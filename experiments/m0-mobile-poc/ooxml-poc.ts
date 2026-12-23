/**
 * M0 Mobile Portability PoC — Pure TypeScript OOXML (.docx) + Native <m:oMath> Generator.
 * Zero Python, zero Node-only APIs, zero external runtime dependencies.
 * Runs identically in browser, Android Capacitor WebView, iOS WKWebView, and Node.
 */

import type { FilteredPaperSnapshot, MediaItem } from "../../packages/paper-core/src/types.ts";

// --- Minimal Pure-TS CRC32 + Uncompressed ZIP Builder ---

const CRC_TABLE = new Uint32Array(256);
for (let i = 0; i < 256; i++) {
  let c = i;
  for (let k = 0; k < 8; k++) {
    c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  }
  CRC_TABLE[i] = c >>> 0;
}

function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) {
    crc = CRC_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function concatBytes(chunks: Uint8Array[]): Uint8Array {
  let total = 0;
  for (const c of chunks) total += c.length;
  const out = new Uint8Array(total);
  let offset = 0;
  for (const c of chunks) {
    out.set(c, offset);
    offset += c.length;
  }
  return out;
}

function u16(v: number): Uint8Array {
  return new Uint8Array([v & 0xff, (v >>> 8) & 0xff]);
}

function u32(v: number): Uint8Array {
  return new Uint8Array([v & 0xff, (v >>> 8) & 0xff, (v >>> 16) & 0xff, (v >>> 24) & 0xff]);
}

export interface ZipEntry {
  name: string;
  data: Uint8Array;
}

export function buildStoredZip(entries: ZipEntry[]): Uint8Array {
  const enc = new TextEncoder();
  const localParts: Uint8Array[] = [];
  const centralParts: Uint8Array[] = [];
  let offset = 0;

  for (const entry of entries) {
    const nameBytes = enc.encode(entry.name);
    const data = entry.data;
    const crc = crc32(data);
    const size = data.length;

    const localHeader = concatBytes([
      u32(0x04034b50),
      u16(20),
      u16(0x0800), // UTF-8 filename flag
      u16(0), // method: store
      u16(0),
      u16(0),
      u32(crc),
      u32(size),
      u32(size),
      u16(nameBytes.length),
      u16(0),
      nameBytes,
    ]);
    localParts.push(localHeader, data);

    const centralHeader = concatBytes([
      u32(0x02014b50),
      u16(20),
      u16(20),
      u16(0x0800),
      u16(0),
      u16(0),
      u16(0),
      u32(crc),
      u32(size),
      u32(size),
      u16(nameBytes.length),
      u16(0),
      u16(0),
      u16(0),
      u16(0),
      u32(0),
      u32(offset),
      nameBytes,
    ]);
    centralParts.push(centralHeader);
    offset += localHeader.length + size;
  }

  const centralDir = concatBytes(centralParts);
  const eocd = concatBytes([
    u32(0x06054b50),
    u16(0),
    u16(0),
    u16(entries.length),
    u16(entries.length),
    u32(centralDir.length),
    u32(offset),
    u16(0),
  ]);

  return concatBytes([...localParts, centralDir, eocd]);
}

// --- XML & LaTeX -> Native Office MathML (<m:oMath>) ---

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
    // Check base^sup or base_sub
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

function makeImageParagraphXml(rId: string, docPrId: number, alt: string): string {
  // 80mm x 45mm in EMUs (1 mm = 36000 EMU)
  const cx = 80 * 36000;
  const cy = 45 * 36000;
  return `<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="${cx}" cy="${cy}"/><wp:docPr id="${docPrId}" name="Picture ${docPrId}" descr="${escXml(alt)}"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="${docPrId}" name="image${docPrId}.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="${rId}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>`;
}

export function generateMobileDocx(
  snapshot: FilteredPaperSnapshot,
  assets: Record<string, Uint8Array>
): Uint8Array {
  const bodyBlocks: string[] = [];
  const imageRels: Array<{ rId: string; target: string; bytes: Uint8Array }> = [];
  let imgCounter = 0;

  const renderMedia = (items: MediaItem[]) => {
    for (const m of items) {
      if (m.type === "table") {
        bodyBlocks.push(makeTableXml(m.rows));
      } else if (m.type === "image") {
        const bytes = assets[m.asset_id];
        if (bytes) {
          imgCounter += 1;
          const rId = `rIdImg${imgCounter}`;
          const target = `media/image${imgCounter}.png`;
          imageRels.push({ rId, target, bytes });
          bodyBlocks.push(makeImageParagraphXml(rId, imgCounter, m.alt));
        }
      }
    }
  };

  const subtitle =
    snapshot.audience === "student"
      ? `总分：${snapshot.total_score} 分（学生卷）`
      : `总分：${snapshot.total_score} 分（教师解析版）`;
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
        bodyBlocks.push(makeParagraph(`${qNo}. ${q.stem}`));
        renderMedia(q.media);
        if (q.options.length > 0) {
          bodyBlocks.push(makeParagraph(q.options.map((o) => `${o.key}. ${o.text}`).join("   ")));
        }
        q.subparts.forEach((part, idx) => {
          bodyBlocks.push(makeParagraph(`(${idx + 1}) ${part.stem}`));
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
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>`;

  const contentTypesXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="png" ContentType="image/png"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>`;

  const enc = new TextEncoder();
  const zipEntries: ZipEntry[] = [
    { name: "[Content_Types].xml", data: enc.encode(contentTypesXml) },
    { name: "_rels/.rels", data: enc.encode(rootRelsXml) },
    { name: "word/_rels/document.xml.rels", data: enc.encode(docRelsXml) },
    { name: "word/document.xml", data: enc.encode(documentXml) },
    ...imageRels.map((r) => ({ name: `word/${r.target}`, data: r.bytes })),
  ];

  return buildStoredZip(zipEntries);
}
