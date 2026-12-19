import { snapshotToTypstSource } from "../../packages/paper-core/src/typst";
import type { FilteredPaperSnapshot, MediaItem } from "../../packages/paper-core/src/types";
import { getLocalAsset } from "./localStore";
import { saveOrShareFile } from "./nativeExport";

export interface ExportTypstResult {
  assetCount: number;
  missingAssetIds: string[];
}

function collectSnapshotAssetIds(snapshot: FilteredPaperSnapshot): string[] {
  const ids = new Set<string>();
  const scan = (items: MediaItem[] | undefined) => {
    if (!items) return;
    for (const m of items) {
      if (m.type === "image" && m.asset_id) ids.add(m.asset_id);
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

export async function exportTypstSourceFile(
  snapshot: FilteredPaperSnapshot,
  filename: string
): Promise<ExportTypstResult> {
  const ids = collectSnapshotAssetIds(snapshot);
  const imagePathByAssetId: Record<string, string> = {};
  const missingAssetIds: string[] = [];

  await Promise.all(
    ids.map(async (id) => {
      const local = await getLocalAsset(id);
      if (local) {
        const ext = (local.ext || "png").toLowerCase().replace(/^\./, "");
        imagePathByAssetId[id] = `assets/${id}.${ext}`;
      } else {
        missingAssetIds.push(id);
      }
    })
  );

  const typSource = snapshotToTypstSource(snapshot, imagePathByAssetId);
  const bytes = new TextEncoder().encode(typSource);
  await saveOrShareFile(filename, bytes, "text/plain;charset=utf-8");
  return {
    assetCount: Object.keys(imagePathByAssetId).length,
    missingAssetIds,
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
