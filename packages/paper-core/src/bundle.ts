/**
 * Pure TypeScript `.paper.zip` offline bundle builder & parser.
 * Interoperable with Python `zipfile` (supports both STORED and DEFLATED).
 */

import type { MediaItem, PaperDocument } from "./types.ts";
import { buildStoredZip, parseZip, type ZipEntry } from "./zip.ts";

export interface PaperBundleManifest {
  format: "tutoros-paper-bundle";
  version: 1;
  paper_id: string;
  title: string;
  subject_id: string;
  revision: number;
  version_digest: string;
  asset_ids: string[];
  created_at: string;
}

export interface BundleAssetInput {
  bytes: Uint8Array;
  ext?: string;
}

export interface ParsedPaperBundle {
  manifest: PaperBundleManifest;
  document: PaperDocument;
  assets: Record<string, { bytes: Uint8Array; ext: string }>;
}

export function collectReferencedAssetIds(doc: PaperDocument): string[] {
  const ids = new Set<string>();
  const scanMedia = (items: MediaItem[] | undefined) => {
    if (!items) return;
    for (const m of items) {
      if (m.type === "image" && m.asset_id) {
        ids.add(m.asset_id);
      }
    }
  };
  for (const sec of doc.sections) {
    for (const grp of sec.groups) {
      scanMedia(grp.media);
      for (const q of grp.questions) {
        scanMedia(q.media);
        for (const part of q.subparts ?? []) {
          scanMedia(part.media);
        }
      }
    }
  }
  return Array.from(ids);
}

export function buildPaperBundle(
  doc: PaperDocument,
  assets: Record<string, BundleAssetInput | Uint8Array> = {},
  options?: { created_at?: string }
): Uint8Array {
  const assetIds = collectReferencedAssetIds(doc);
  const enc = new TextEncoder();
  const entries: ZipEntry[] = [];

  for (const assetId of assetIds) {
    const raw = assets[assetId];
    if (!raw) {
      throw new Error(`缺少试卷引用的图片资产: ${assetId}`);
    }
    const bytes = raw instanceof Uint8Array ? raw : raw.bytes;
    const ext = raw instanceof Uint8Array ? "png" : (raw.ext || "png").replace(/^\./, "");
    entries.push({
      name: `assets/${assetId}.${ext}`,
      data: bytes,
    });
  }

  const manifest: PaperBundleManifest = {
    format: "tutoros-paper-bundle",
    version: 1,
    paper_id: doc.meta.id,
    title: doc.meta.title,
    subject_id: doc.meta.subject_id,
    revision: doc.meta.revision,
    version_digest: doc.meta.version_digest ?? "",
    asset_ids: assetIds,
    created_at: options?.created_at ?? new Date().toISOString(),
  };

  entries.unshift(
    { name: "manifest.json", data: enc.encode(JSON.stringify(manifest, null, 2)) },
    { name: "paper.json", data: enc.encode(JSON.stringify(doc, null, 2)) }
  );

  return buildStoredZip(entries);
}

export async function parsePaperBundle(zipBytes: Uint8Array): Promise<ParsedPaperBundle> {
  const files = await parseZip(zipBytes);
  const manifestBytes = files["manifest.json"];
  const paperBytes = files["paper.json"];

  if (!manifestBytes) {
    throw new Error("无效的 .paper.zip：缺少 manifest.json");
  }
  if (!paperBytes) {
    throw new Error("无效的 .paper.zip：缺少 paper.json");
  }

  const dec = new TextDecoder();
  let manifest: PaperBundleManifest;
  let doc: PaperDocument;

  try {
    manifest = JSON.parse(dec.decode(manifestBytes)) as PaperBundleManifest;
  } catch {
    throw new Error("无效的 .paper.zip：manifest.json 不是合法 JSON");
  }

  try {
    doc = JSON.parse(dec.decode(paperBytes)) as PaperDocument;
  } catch {
    throw new Error("无效的 .paper.zip：paper.json 不是合法 JSON");
  }

  if (manifest.format !== "tutoros-paper-bundle" || manifest.version !== 1) {
    throw new Error("不支持的 .paper.zip 清单格式或版本");
  }

  if (
    !doc ||
    typeof doc !== "object" ||
    doc.schema_version !== "1.0" ||
    !doc.meta ||
    typeof doc.meta !== "object" ||
    !Array.isArray(doc.sections)
  ) {
    throw new Error("无效的 .paper.zip：paper.json 结构不合法");
  }

  const assets: Record<string, { bytes: Uint8Array; ext: string }> = {};
  for (const [entryName, bytes] of Object.entries(files)) {
    const match = /^assets\/([^/.]+)\.([A-Za-z0-9]+)$/.exec(entryName);
    if (entryName === "manifest.json" || entryName === "paper.json") continue;
    if (!match || !/^[a-f0-9]{64}$/.test(match[1]) || !/^(png|jpe?g|webp)$/i.test(match[2]) || assets[match[1]]) {
      throw new Error("备份图片重复或格式无效");
    }
    assets[match[1]] = { bytes, ext: match[2].toLowerCase() };
  }
  if (Object.keys(assets).length > 200) throw new Error("备份图片超过 200 张");
  const requiredAssets = collectReferencedAssetIds(doc);
  for (const assetId of requiredAssets) {
    if (!assets[assetId]) {
      throw new Error(`无效的 .paper.zip：缺少引用的图片资产 ${assetId}`);
    }
  }

  return { manifest, document: doc, assets };
}
