import {
  buildTypstPackage,
  collectSnapshotAssetIds,
  type TypstAssetInput,
} from "../../packages/paper-core/src/typst";
import type { FilteredPaperSnapshot } from "../../packages/paper-core/src/types";
import { getLocalAsset } from "./localStore";
import { saveOrShareFile } from "./nativeExport";

export interface ExportTypstResult {
  filename: string;
  isZip: boolean;
  assetCount: number;
  missingAssetIds: string[];
}

export async function exportTypstSourceFile(
  snapshot: FilteredPaperSnapshot,
  filename: string
): Promise<ExportTypstResult> {
  const ids = collectSnapshotAssetIds(snapshot);
  const assets: Record<string, TypstAssetInput> = {};

  await Promise.all(
    ids.map(async (id) => {
      const local = await getLocalAsset(id);
      if (local) {
        assets[id] = { bytes: local.bytes, ext: local.ext };
      }
    })
  );

  const pkg = buildTypstPackage(snapshot, filename, assets);
  await saveOrShareFile(pkg.filename, pkg.bytes, pkg.mimeType);
  return {
    filename: pkg.filename,
    isZip: pkg.isZip,
    assetCount: pkg.assetCount,
    missingAssetIds: pkg.missingAssetIds,
  };
}

export function triggerOfflinePrintPdf(onBeforePrint?: () => void): void {
  onBeforePrint?.();
  if (typeof window.requestAnimationFrame === "function") {
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => {
        window.print();
      });
    });
  } else {
    window.print();
  }
}
