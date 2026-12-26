import {
  buildTypstPackage,
  collectSnapshotAssetIds,
  type TypstAssetInput,
} from "../../packages/paper-core/src/typst";
import type { FilteredPaperSnapshot } from "../../packages/paper-core/src/types";
import { verifyAssetId } from "../../packages/paper-core/src/assetIntegrity";
import { getLocalAsset } from "./localStore";
import { saveOrShareFile } from "./nativeExport";

export interface ExportTypstResult {
  filename: string;
  isZip: boolean;
  assetCount: number;
  missingAssetIds: string[];
}

export async function loadPrintImages(snapshot: FilteredPaperSnapshot) {
  const assets: Record<string, TypstAssetInput> = {};
  for (const id of collectSnapshotAssetIds(snapshot)) {
    const local = await getLocalAsset(id);
    if (!local) throw new Error("题图尚未下载，请补齐后再导出。");
    await verifyAssetId(id, local.bytes);
    if (local.ext !== "webp" && String.fromCharCode(...local.bytes.slice(8, 12)) !== "WEBP") {
      assets[id] = { bytes: local.bytes, ext: local.ext };
      continue;
    }
    const bitmap = await createImageBitmap(new Blob([new Uint8Array(local.bytes)]));
    try {
      const canvas = document.createElement("canvas");
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("无法转换题图");
      context.drawImage(bitmap, 0, 0);
      const png = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, "image/png"));
      if (!png) throw new Error("无法转换 WebP 题图");
      assets[id] = { bytes: new Uint8Array(await png.arrayBuffer()), ext: "png" };
    } finally {
      bitmap.close();
    }
  }
  return assets;
}

export async function exportTypstSourceFile(
  snapshot: FilteredPaperSnapshot,
  filename: string
): Promise<ExportTypstResult> {
  const assets = await loadPrintImages(snapshot);
  const pkg = buildTypstPackage(snapshot, filename, assets);
  await saveOrShareFile(pkg.filename, pkg.bytes, pkg.mimeType);
  return {
    filename: pkg.filename,
    isZip: pkg.isZip,
    assetCount: pkg.assetCount,
    missingAssetIds: pkg.missingAssetIds,
  };
}

export async function triggerOfflinePrintPdf(snapshot: FilteredPaperSnapshot) {
  const expected = collectSnapshotAssetIds(snapshot);
  for (const id of expected) {
    const local = await getLocalAsset(id);
    if (!local) throw new Error("题图尚未下载，请补齐后再打印。");
    await verifyAssetId(id, local.bytes);
  }
  for (let frame = 0; frame < 120; frame++) {
    await new Promise(requestAnimationFrame);
    const sheet = document.querySelector(".paper-sheet");
    if (!sheet || sheet.querySelector(".asset-missing")) continue;
    const images = Array.from(sheet.querySelectorAll<HTMLImageElement>(".preview-figure img"));
    if (images.length < expected.length || images.length !== sheet.querySelectorAll(".preview-figure").length) continue;
    await Promise.all(images.map(img => img.decode()));
    if (!sheet.isConnected || images.some(img => !img.isConnected)) throw new Error("预览已变更，请再次打印。");
    window.print();
    return;
  }
  throw new Error("题图尚未就绪，请检查预览后再次打印。");
}
